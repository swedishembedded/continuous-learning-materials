#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
"""Write a verifier's verdict: reward.json, reward.txt, report.json, verification.json.

    grade.py OUT_DIR SCORING REASON [--reward R | --environment-error] [NAME=VALUE ...]

``NAME=VALUE`` are metrics in [0, 1], recorded separately so a report can tell
a correct fix from a clean delivery, a failed build from a wrong simulation.
The reward follows the task's declared scoring policy:

* ``all``: the minimum of the metrics (every one must be full for a pass);
* ``functional``: the ``functional_correctness`` metric alone, the others being
  recorded only.

``--reward R`` is for a verifier with no metrics (the reward is the verdict).
``--environment-error`` records that the trial could not be judged (a simulator
fault, not the agent's work): verification.json says so, no reward is written
and the exit status is 3, so Harbor raises instead of counting a fail.

``environment_valid`` is 1 in every graded trial's reward.json. Stdlib only.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

SCHEMA = "materials.verification/1"
POLICIES = ("all", "functional")
EXIT_ENVIRONMENT_ERROR = 3


def reward_for(policy: str, metrics: dict[str, float]) -> float:
    if policy == "functional":
        if "functional_correctness" not in metrics:
            raise SystemExit("scoring 'functional' needs the functional_correctness metric")
        return metrics["functional_correctness"]
    return min(metrics.values())


def main(argv: list[str]) -> int:
    if len(argv) < 3 or argv[1] not in POLICIES:
        print(__doc__, file=sys.stderr)
        return 2
    out, policy, reason = Path(argv[0]), argv[1], argv[2]
    rest = argv[3:]
    explicit = environment_error = None
    if rest[:1] == ["--environment-error"]:
        environment_error, rest = True, rest[1:]
    elif rest[:1] == ["--reward"]:
        explicit, rest = float(rest[1]), rest[2:]
    metrics = {}
    for item in rest:
        name, _, value = item.partition("=")
        metrics[name] = float(value)
        if not 0.0 <= metrics[name] <= 1.0:
            raise SystemExit(f"metric {item}: must be in [0, 1]")
    out.mkdir(parents=True, exist_ok=True)

    if environment_error:
        verdict, reward = "environment_error", None
    else:
        reward = explicit if explicit is not None else reward_for(policy, metrics)
        verdict = "pass" if reward >= 1.0 else "fail"
        (out / "reward.json").write_text(
            json.dumps({"reward": reward, **metrics, "environment_valid": 1.0}) + "\n"
        )
        (out / "reward.txt").write_text(f"{reward:g}\n")
    (out / "report.json").write_text(json.dumps({"note": reason}) + "\n")
    (out / "verification.json").write_text(
        json.dumps(
            {
                "schema": SCHEMA,
                "verdict": verdict,
                "reason": reason,
                "scoring": policy,
                "reward": reward,
                "metrics": {**metrics, "environment_valid": 0.0 if environment_error else 1.0},
            },
            indent=2,
        )
        + "\n"
    )
    return EXIT_ENVIRONMENT_ERROR if environment_error else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
