# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Swedish Embedded AB implements solutions for measuring language models the same way every time, for its clients. If your team
# needs expertise in protocol-pinned, reproducible model evaluation then you can procure our services by sending an email to
# info@swedishembedded.com.
"""Run protocols: how an exam's items are put to a model, as a named property of a measurement.

* ``agent``: an agent works each task in its sandbox (run outside this repository, judged with a verdict).
* ``direct-completion``: one greedy completion per item against the serving endpoint, a neutral request (the item's instruction plus
  the environment's one-sentence suffix, no system prompt), thinking off, judged by the collection's own check. This mode talks to the
  endpoint directly.

An environment declares what it supports in ``environments/<name>/protocols.toml``; a collection names its environment as its generator.
The check is a ``normaliser``: the answer is the reply's last fenced block, else the whole reply; it is right when the environment's
``normalise`` of it equals that of the item's reference.

Every item ends in one outcome (``OUTCOMES``): ``right`` or ``wrong``, or a failure that is never a wrong answer: the endpoint failed
(``timeout``, ``server_error``, ``no_reply``), the reply cannot be graded (``truncated``: the token budget ended it, unless the environment
declares ``truncated = "graded"``, its registered protocol grading every reply as written; ``malformed``: no answer of the declared shape
in it), the item's own truth is refused by its check (``bad_task``), or anything else (``unclassified``)."""

from __future__ import annotations

import concurrent.futures
import http.client
import importlib.util
import json
import re
import socket
import ssl
import time
import tomllib
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from materials.errors import UsageError

AGENT = "agent"
DIRECT_COMPLETION = "direct-completion"
PROTOCOLS = (AGENT, DIRECT_COMPLETION)

RIGHT, WRONG = "right", "wrong"
INFRA_FAILURES = ("timeout", "server_error", "no_reply")  # the endpoint failed: a rerun can fix it
RESPONSE_FAILURES = ("truncated", "malformed")  # the reply holds no gradable answer
TASK_FAILURES = ("bad_task",)  # the item's verifier refuses its own truth
UNCLASSIFIED = "unclassified"  # anything the examiner could not place: always invalidates a verdict
FAILURES = (*INFRA_FAILURES, *RESPONSE_FAILURES, *TASK_FAILURES, UNCLASSIFIED)
OUTCOMES = (RIGHT, WRONG, *FAILURES)
# What each outcome says of the measurement: graded, the model's endpoint failed, its token budget ended the reply, or the exam or the
# examiner is broken (``invalid_task``, ``verifier_error``: never tolerated by a verdict).
STATUS = {"right": "graded", "wrong": "graded", "timeout": "model_error", "server_error": "model_error", "no_reply": "model_error",
          "malformed": "model_error", "truncated": "budget_exhausted", "bad_task": "invalid_task", "unclassified": "verifier_error"}
INTEGRITY_STATUSES = ("invalid_task", "verifier_error")

TRUNCATION_POLICIES = ("failure", "graded")  # what a reply the token cap ended is: a classified failure, or the answer as written
MAX_TOKENS = 2048
RETRIES = 3
RETRY_WAIT_SECONDS = 5
REQUEST_TIMEOUT_SECONDS = 900
THREADS = 64
_FENCE = re.compile(r"```[a-zA-Z0-9_-]*\n(.*?)```", re.S)


@dataclass(frozen=True)
class Sampling:
    """How each item is asked. The default is the registered protocol (one greedy completion, thinking off, ``MAX_TOKENS``); a variant
    (thinking on, several samples at a temperature graded by their majority answer, another token budget) is a descriptive measurement
    whose terms every record carries, so its grades are never mistaken for the registered protocol's."""

    thinking: bool = False
    samples: int = 1
    temperature: float = 0.0
    max_tokens: int = MAX_TOKENS

    def __post_init__(self) -> None:
        if self.samples < 1 or self.max_tokens < 1 or self.temperature < 0:
            raise UsageError("sampling needs at least one sample, a positive token budget and a temperature of at least 0")


def description(declaration: Declaration, sampling: Sampling = Sampling()) -> dict:
    """What a verdict records of the protocol it was measured under."""
    terms = {"name": DIRECT_COMPLETION, "completions_per_item": sampling.samples, "temperature": sampling.temperature,
             "thinking": "on" if sampling.thinking else "off", "system_prompt": "none", "max_tokens": sampling.max_tokens,
             "answer": "last fenced block, else the whole reply", "truncated": declaration.truncated, "compare": "the collection's own check"}
    if sampling.samples > 1:
        terms["aggregate"] = "majority"  # the most frequent normalised answer of the samples, a tie going to the one given first
    return terms


@dataclass(frozen=True)
class Declaration:
    """What an environment's ``protocols.toml`` says."""

    supported: tuple[str, ...]
    request_suffix: str
    normalise: Callable[[str], list[str]]
    comment_patterns: dict[str, str]
    truncated: str = "failure"  # TRUNCATION_POLICIES: an exam whose registered protocol grades every reply as written says "graded"


def load_declaration(environment: Path) -> Declaration:
    path = environment / "protocols.toml"
    try:
        data = tomllib.loads(path.read_text())
    except (OSError, ValueError) as exc:
        raise UsageError(f"{path}: the environment declares no protocols ({exc})") from None
    supported = tuple(data.get("supported", ()))
    unknown = [p for p in supported if p not in PROTOCOLS]
    if unknown:
        raise UsageError(f"{path}: unknown protocols {unknown} (known: {list(PROTOCOLS)})")
    direct = data.get(DIRECT_COMPLETION, {})
    truncated = direct.get("truncated", "failure")
    if truncated not in TRUNCATION_POLICIES:
        raise UsageError(f"{path}: [{DIRECT_COMPLETION}].truncated must be one of {list(TRUNCATION_POLICIES)}")
    normaliser = direct.get("normaliser")
    if not normaliser:
        raise UsageError(f"{path}: [{DIRECT_COMPLETION}] declares the environment's check as a normaliser")
    normalise = _load_normaliser(environment, normaliser)
    return Declaration(supported, direct.get("request_suffix", ""), normalise, dict(data.get("overlap", {}).get("comments", {})), truncated)


def _load_normaliser(environment: Path, relative: str) -> Callable[[str], list[str]]:
    file = environment / relative
    spec = importlib.util.spec_from_file_location(f"_materials_normaliser_{environment.name}", file)
    if spec is None or spec.loader is None:
        raise UsageError(f"{file}: cannot load the environment's check")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if not callable(getattr(module, "normalise", None)):
        raise UsageError(f"{file}: a check used by direct-completion defines normalise()")
    return module.normalise


def require_supported(declaration: Declaration, protocol: str, environment: str) -> None:
    if protocol not in PROTOCOLS:
        raise UsageError(f"unknown protocol {protocol!r} (known: {list(PROTOCOLS)})")
    if protocol not in declaration.supported:
        raise UsageError(f"environment {environment} does not support protocol {protocol!r} (it supports {list(declaration.supported)})")


@dataclass(frozen=True)
class Graded:
    """One item's outcome, why, and the identity the server reported for the reply (``brain`` of the reply; None when it gave none)."""

    outcome: str
    detail: str = ""
    served: dict | None = None

    def __post_init__(self) -> None:
        if self.outcome not in OUTCOMES:
            raise ValueError(f"unknown outcome {self.outcome!r}")


class DirectCompletion:
    """The ``direct-completion`` protocol for one collection: grade items against an endpoint."""

    def __init__(self, declaration: Declaration, sampling: Sampling = Sampling(), tls: ssl.SSLContext | None = None) -> None:
        self.declaration = declaration
        self.sampling = sampling
        self.suffix = declaration.request_suffix
        self.tls = tls  # how an https:// endpoint's certificate is verified (its own authority added); None: the system's roots

    @staticmethod
    def answer_of(reply: str) -> str:
        blocks = _FENCE.findall(reply)
        return blocks[-1] if blocks else reply

    def grade(self, item: dict, reply: str, finish_reason: str | None = None, served: dict | None = None) -> Graded:
        """The outcome of ``reply`` to ``item``."""
        if finish_reason == "length" and self.declaration.truncated == "failure":
            return Graded("truncated", "the token budget ended the reply", served)
        if not reply.strip():
            return Graded("no_reply", "the reply is empty", served)
        same = self.declaration.normalise(self.answer_of(reply)) == self.declaration.normalise(item["reference"])
        return Graded(RIGHT if same else WRONG, "", served)

    def request_body(self, model: str, instruction: str) -> dict:
        return {"model": model, "messages": [{"role": "user", "content": instruction + self.suffix}], "max_tokens": self.sampling.max_tokens,
                "temperature": self.sampling.temperature, "chat_template_kwargs": {"enable_thinking": self.sampling.thinking}}

    def sample_answer(self, item: dict, reply: str) -> tuple:
        """One sample's answer as the check compares it (the normalised last fenced block, else the whole reply)."""
        return tuple(self.declaration.normalise(self.answer_of(reply)))

    def majority(self, item: dict, answers: list[tuple], served: dict | None = None) -> Graded:
        """The samples' majority answer graded: the most frequent, a tie going to the answer given first."""
        counts: dict[tuple, int] = {}
        for answer in answers:
            counts[answer] = counts.get(answer, 0) + 1
        chosen = max(counts, key=lambda a: (counts[a], -answers.index(a)))
        same = list(chosen) == list(self.declaration.normalise(item["reference"]))
        return Graded(RIGHT if same else WRONG, f"majority of {len(answers)}: {counts[chosen]}", served)

    def ask(self, base_url: str, key: str, model: str, item: dict) -> Graded:
        """One item against the endpoint (each of its samples, graded by their majority, when the sampling asks for several)."""
        if self.sampling.samples == 1:
            return self._ask_once(base_url, key, model, item)
        answers, served = [], None
        for _ in range(self.sampling.samples):
            reply = self._ask_once(base_url, key, model, item, keep_reply=True)
            if isinstance(reply, Graded):  # a failed sample: the item ends in that failure class, never a wrong answer
                return reply
            text, finish, identity = reply
            if finish == "length" and self.declaration.truncated == "failure":
                return Graded("truncated", "the token budget ended a sample", identity)
            served = served or identity
            answers.append(self.sample_answer(item, text))
        return self.majority(item, answers, served)

    def _ask_once(self, base_url: str, key: str, model: str, item: dict, keep_reply: bool = False):
        """One completion. A transient failure (timeout, connection, 5xx) is retried; what remains is its class. ``keep_reply`` returns
        the reply's (content, finish reason, served identity) instead of its grade."""
        request = urllib.request.Request(
            f"{base_url}/v1/chat/completions", json.dumps(self.request_body(model, item["instruction"])).encode(),
            {"Authorization": "Bearer " + key, "content-type": "application/json"},
        )
        failure = Graded(UNCLASSIFIED, "no attempt was made")
        for attempt in range(RETRIES):
            if attempt:
                time.sleep(RETRY_WAIT_SECONDS)
            try:
                body = urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS, context=self.tls).read()
            except urllib.error.HTTPError as exc:
                failure = Graded("server_error", f"HTTP {exc.code}")
                if exc.code < 500:  # the server refused the request: asking again gets the same answer
                    return failure
                continue
            except (TimeoutError, socket.timeout) as exc:
                failure = Graded("timeout", str(exc) or "timed out")
                continue
            except urllib.error.URLError as exc:
                timed_out = isinstance(exc.reason, (TimeoutError, socket.timeout))
                failure = Graded("timeout" if timed_out else "server_error", str(exc.reason))
                continue
            except (ConnectionError, http.client.HTTPException) as exc:
                failure = Graded("server_error", f"{type(exc).__name__}: {exc}")
                continue
            return self._graded_reply(item, body, keep_reply)
        return failure

    def _graded_reply(self, item: dict, body: bytes, keep_reply: bool = False):
        try:
            reply = json.loads(body)
        except ValueError:
            return Graded("server_error", "the reply is not JSON")
        choices = reply.get("choices") if isinstance(reply, dict) else None
        if not choices or not isinstance(choices[0], dict):
            return Graded("no_reply", "the reply has no choice")
        content = (choices[0].get("message") or {}).get("content") or ""
        if keep_reply:
            if not content.strip():
                return Graded("no_reply", "the reply is empty", served_identity(reply))
            return content, choices[0].get("finish_reason"), served_identity(reply)
        return self.grade(item, content, choices[0].get("finish_reason"), served_identity(reply))

    def measure(self, base_url: str, key: str, model: str, items: list[dict], ask_item=None) -> list[Graded]:
        """The outcome of every item, in order. Nothing is dropped: an item whose request broke the examiner itself is ``unclassified``."""
        ask_item = ask_item or self.ask

        def one(item: dict) -> Graded:
            try:
                return ask_item(base_url, key, model, item)
            except Exception as exc:  # noqa: BLE001  (recorded, and it invalidates the verdict)
                return Graded(UNCLASSIFIED, f"{type(exc).__name__}: {exc}")

        with concurrent.futures.ThreadPoolExecutor(THREADS) as pool:
            return list(pool.map(one, items))


def served_identity(reply: dict) -> dict | None:
    """What brain says served a reply (its non-standard ``brain`` object): the base checkpoint's digest and the adapter's, or None."""
    brain = reply.get("brain")
    if not isinstance(brain, dict):
        return None
    adapter = brain.get("adapter")
    return {"base_digest": brain.get("base_digest"), "adapter_digest": adapter.get("digest") if isinstance(adapter, dict) else None}
