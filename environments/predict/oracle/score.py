#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Swedish Embedded AB implements solutions for measuring whether a language model can reason about what code does,
# deterministically and without a judge, for its clients. If your team needs expertise in program-output prediction
# exams then you can procure our services by sending an email to info@swedishembedded.com.
"""Verifier shared by every predict task: deterministic, stdlib only, no model.

    score.py --truth tests/truth.json --workspace DIR --agent-logs DIR --out result.json

The task measures whether the model can say what a program prints, not whether it can write a file. The answer is, in this order:

1. ``DIR/answer.json``, ``{"answer": "<the program's output>"}`` (form ``file``: the required form);
2. when that is missing or unreadable, the agent's final message (the last agent step of the collected ``trajectory.json``, else
   ``stdout.txt``), read by one fixed rule (form ``message``): the last JSON object ``{"answer": "..."}`` in it; else the contents of
   its last fenced code block; else its last non-empty line.

The answer earns the task when it equals the expected output after normalising whitespace: each line has its whitespace runs
collapsed to one space and is stripped, blank lines are dropped (the rule of the evaluator the exams come from). Case, line
order and every other character count, so a sentence around the answer does not match. No model judges anything.

Metrics: ``functional_correctness`` (the reward: the answer is right, from either source), ``answered_in_form`` (answer.json was
written), ``correct_in_form`` (answer.json was written and is right). The last two separate protocol compliance from capability.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # checks.py is beside this file
from checks import Checks, get, MISSING, load_answer, run  # noqa: E402

FILE, MESSAGE = "file", "message"
_ANSWER_OBJECT = re.compile(r'\{\s*"answer"\s*:')
_FENCED_BLOCK = re.compile(r"```[^\n]*\n(.*?)```", re.S)


def normalise(text: str) -> list[str]:
    """The lines of ``text`` with whitespace runs collapsed, blank lines dropped."""
    return [" ".join(line.split()) for line in text.splitlines() if line.strip()]


def final_message(agent_logs: Path | None) -> str | None:
    """What the agent last said: the message of the last agent step of its trajectory, else its collected stdout."""
    if agent_logs is None:
        return None
    try:
        steps = json.loads((agent_logs / "trajectory.json").read_text()).get("steps", [])
        for step in reversed(steps):
            if step.get("source") == "agent" and isinstance(step.get("message"), str) and step["message"].strip():
                return step["message"]
    except (OSError, ValueError, AttributeError):
        pass
    try:
        text = (agent_logs / "stdout.txt").read_text(errors="replace")
    except OSError:
        return None
    return text if text.strip() else None


def extract(message: str) -> str | None:
    """The answer a message states: its last ``{"answer": "..."}`` object; else its last fenced block; else its last non-empty line."""
    decoder, found = json.JSONDecoder(), None
    for match in _ANSWER_OBJECT.finditer(message):
        try:
            value, _ = decoder.raw_decode(message, match.start())
        except ValueError:
            continue
        if isinstance(value, dict) and isinstance(value.get("answer"), str):
            found = value["answer"]
    if found is not None:
        return found
    blocks = _FENCED_BLOCK.findall(message)
    if blocks:
        return blocks[-1]
    lines = [line for line in message.splitlines() if line.strip()]
    return lines[-1] if lines else None


def load(workspace: Path, agent_logs: Path | None = None) -> dict | None:
    """The answer to grade and where it came from: ``{"answer": text, "form": "file" | "message"}``, None when there is none."""
    written = load_answer(workspace)
    if isinstance(get(written, "answer"), str):
        return {"answer": written["answer"], "form": FILE}
    message = final_message(agent_logs)
    stated = extract(message) if message else None
    return None if stated is None else {"answer": stated, "form": MESSAGE}


def score(truth: dict, answer) -> Checks:
    checks = Checks()
    got = get(answer, "answer")
    right = got is not MISSING and isinstance(got, str) and normalise(got) == normalise(truth["expected"]["answer"])
    in_form = get(answer, "form") in (MISSING, FILE) and got is not MISSING and isinstance(got, str)
    checks.add("output", 1, right)
    checks.metrics = {"answered_in_form": float(in_form), "correct_in_form": float(in_form and right)}
    return checks


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:], score, __doc__.splitlines()[0], load=load))
