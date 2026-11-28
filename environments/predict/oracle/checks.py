#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Swedish Embedded AB implements solutions for measuring whether a language model can reason about what code does,
# deterministically and without a judge, for its clients. If your team needs expertise in program-output prediction
# exams then you can procure our services by sending an email to info@swedishembedded.com.
"""The checks the verifier ``score.py`` is made of, stdlib only.

A verifier turns an answer into weighted checks (``Checks``); the reward is their fraction and a task passes at 1.0. A missing or
malformed answer scores 0 on every check. ``VerifierFault`` means the hidden truth disagrees with the verifier's own recomputation:
the trial is an environment error (exit 2), never a fail."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

MISSING = object()


class VerifierFault(Exception):
    """The truth disagrees with the verifier's own recomputation: not the agent's fault."""


def get(obj, *path):
    for key in path:
        if not isinstance(obj, dict) or key not in obj:
            return MISSING
        obj = obj[key]
    return obj


class Checks:
    def __init__(self) -> None:
        self.rows: list[tuple[str, float, float, bool]] = []  # name, weight, score, invariant
        self.vetoes: list[tuple[str, bool]] = []              # forbidden actions: any violation scores 0 whatever else is right
        self.metrics: dict[str, float] = {}                   # further graded aspects beside the reward, each in [0, 1] (recorded, not in the fraction)

    def add(self, name: str, weight: float, score: float, invariant: bool = False) -> None:
        self.rows.append((name, weight, float(score), invariant))

    def fraction(self) -> float:
        if not all(ok for _, ok in self.vetoes):
            return 0.0
        total = sum(w for _, w, _, _ in self.rows)
        return min(1.0, sum(w * s for _, w, s, _ in self.rows) / total) if total else 0.0

    def invariants(self) -> float:
        if not all(ok for _, ok in self.vetoes):
            return 0.0
        rows = [(w, s) for _, w, s, inv in self.rows if inv]
        return sum(w * s for w, s in rows) / sum(w for w, _ in rows) if rows else 1.0


def load_answer(workspace: Path):
    try:
        return json.loads((workspace / "answer.json").read_text())
    except (OSError, ValueError):
        return None


def run(argv: list[str], score, description: str, load=None) -> int:
    """The verifier command line: ``--truth FILE --workspace DIR --out FILE``; ``score(truth, answer) -> Checks``; a custom ``load(workspace, agent_logs)`` reads the state to grade."""
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--truth", required=True, type=Path)
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--agent-logs", type=Path, default=None, help="the collected agent logs (what a task service recorded is there)")
    args = parser.parse_args(argv)
    truth = json.loads(args.truth.read_text())
    answer = load(args.workspace, args.agent_logs) if load else load_answer(args.workspace)
    try:
        checks = score(truth, answer)
    except VerifierFault as exc:
        print(f"verifier fault: {exc}", file=sys.stderr)
        return 2
    fraction = checks.fraction()
    failed = [f"VETO {n}" for n, ok in checks.vetoes if not ok] + [f"{n}={s:.2f}" for n, _, s, _ in checks.rows if s < 1]
    reason = f"functional_correctness {fraction:.4f}" + (f"; short: {', '.join(failed[:12])}" if failed else "; all checks pass")
    if answer is None:
        reason = "no readable answer; " + reason
    args.out.write_text(json.dumps({
        "metrics": {"functional_correctness": fraction, "invariants_hold": checks.invariants(), **checks.metrics},
        "reason": reason,
        "checks": [{"name": n, "weight": w, "score": s} for n, w, s, _ in checks.rows],
    }, indent=1) + "\n")
    return 0
