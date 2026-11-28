# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Swedish Embedded AB implements solutions for examining learning systems independently of the systems that learn for its clients.
# If your team needs expertise in sealed, signed evaluation of self-improving models then you can procure our services by
# sending an email to info@swedishembedded.com.
"""The candidate inbox and outbox (README, "The Lua environment and the examiner").

A producer writes ``<inbox>/<series>/<step>/candidate.json`` and optionally ``training-tasks.jsonl`` (the material the candidate trained
on, for the overlap audit and, when the plan asks, the exclusion of overlapping items: a step's material is its own file and
every earlier step's of the same series); the examiner writes ``<outbox>/<series>/<step>.json`` (the signed aggregate verdict of that step against the
previous step, step 1 against the baseline) and ``<outbox>/plan-verdict.json`` (the examination plan's verdict). Item-level grades and
the collection's exam stay in the examiner's private directory and never reach either."""

from __future__ import annotations

import ctypes
import ctypes.util
import os
import struct
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from materials.errors import ExternalToolError
from materials.examination import plan as plan_module
from materials.examination.examine import Examiner, examine, load_candidate
from materials.jsonio import atomic_write_bytes, dumps_pretty
from materials.signing import sign

TRAINING_MATERIAL = "training-tasks.jsonl"
CANDIDATE = "candidate.json"
IN_CLOSE_WRITE, IN_MOVED_TO, IN_CREATE, IN_ISDIR = 0x8, 0x80, 0x100, 0x40000000


def candidate_dir(inbox: Path, series: str, step: int) -> Path:
    return inbox / series / str(step)


def verdict_path(outbox: Path, series: str, step: int) -> Path:
    return outbox / series / f"{step}.json"


def examine_step(ex: Examiner, inbox: Path, outbox: Path, series: str, step: int) -> dict | None:
    """The verdict of a step (written to the outbox), or None while its predecessor's candidate has not arrived. Step 1 follows the baseline."""
    directory = candidate_dir(inbox, series, step)
    candidate = load_candidate(directory / CANDIDATE)
    predecessor = None
    if step > 1:
        earlier = candidate_dir(inbox, series, step - 1) / CANDIDATE
        if not earlier.is_file():
            return None
        predecessor = load_candidate(earlier)
    earlier = [candidate_dir(inbox, series, n) / TRAINING_MATERIAL for n in range(1, step)]  # a later generation trains on top of the earlier ones
    verdict = examine(ex, candidate, predecessor, directory / TRAINING_MATERIAL, earlier)
    atomic_write_bytes(verdict_path(outbox, series, step), dumps_pretty(verdict))
    return verdict


def write_plan_verdict(plan: plan_module.Plan, outbox: Path, key: Ed25519PrivateKey, path: Path | None = None) -> dict:
    """Sign and write the plan's verdict over the outbox to ``path`` (default ``<outbox>/plan-verdict.json``; another file of the outbox
    root lets several plans judge the same verdicts)."""
    signed = sign(plan_module.evaluate(plan, outbox, key), key)
    atomic_write_bytes(path or outbox / plan_module.VERDICT_FILE, dumps_pretty(signed))
    return signed


def pending(inbox: Path, outbox: Path, steps: tuple[int, ...]) -> list[tuple[str, int]]:
    """Candidates in the inbox that have no verdict, in series and step order."""
    found = []
    for series in sorted(p.name for p in inbox.iterdir() if p.is_dir()) if inbox.is_dir() else []:
        for step in sorted(steps):
            if (candidate_dir(inbox, series, step) / CANDIDATE).is_file() and not verdict_path(outbox, series, step).is_file():
                found.append((series, step))
    return found


def drain(ex: Examiner, plan: plan_module.Plan, inbox: Path, outbox: Path, log=print, plan_verdict: Path | None = None) -> int:
    """Examine every pending candidate whose predecessor is there and refresh the plan's verdict; returns how many verdicts were written."""
    written = 0
    progress = True
    while progress:
        progress = False
        for series, step in pending(inbox, outbox, plan.steps):
            if examine_step(ex, inbox, outbox, series, step) is not None:
                write_plan_verdict(plan, outbox, ex.key, plan_verdict)
                log(f"verdict {series}/{step}")
                written += 1
                progress = True
    return written


class Inotify:
    """Blocking inotify on the inbox tree: the wait for a producer's files is one read that returns when a file is closed after writing
    or moved into place, not a poll."""

    def __init__(self) -> None:
        libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
        self._libc = libc
        self.fd = libc.inotify_init()
        if self.fd < 0:
            raise ExternalToolError("inotify is not available")
        self.watched: dict[int, Path] = {}

    def watch(self, path: Path) -> None:
        descriptor = self._libc.inotify_add_watch(self.fd, os.fsencode(path), IN_CLOSE_WRITE | IN_MOVED_TO | IN_CREATE)
        if descriptor >= 0:
            self.watched[descriptor] = path

    def watch_tree(self, root: Path) -> None:
        self.watch(root)
        for directory in [p for p in root.rglob("*") if p.is_dir()]:
            self.watch(directory)

    def wait(self) -> list[Path]:
        data = os.read(self.fd, 4096)
        paths, offset = [], 0
        while offset < len(data):
            descriptor, mask, _, length = struct.unpack_from("iIII", data, offset)
            name = data[offset + 16: offset + 16 + length].split(b"\0", 1)[0].decode()
            offset += 16 + length
            path = self.watched.get(descriptor, Path()) / name
            if mask & IN_ISDIR and mask & IN_CREATE:
                self.watch_tree(path)
                paths += [p for p in path.rglob("*") if p.is_file()]  # what was written before the watch existed
            paths.append(path)
        return paths


def watch(ex: Examiner, plan: plan_module.Plan, inbox: Path, outbox: Path, log=print, stop_when=lambda: False,
          plan_verdict: Path | None = None) -> None:
    """Examine what is pending, then block until a candidate file is written; repeat. Ends when ``stop_when`` says so."""
    inbox.mkdir(parents=True, exist_ok=True)
    notify = Inotify()
    notify.watch_tree(inbox)
    drain(ex, plan, inbox, outbox, log, plan_verdict)
    while not stop_when():
        touched = notify.wait()
        if any(p.name in (CANDIDATE, TRAINING_MATERIAL) for p in touched):
            drain(ex, plan, inbox, outbox, log, plan_verdict)
