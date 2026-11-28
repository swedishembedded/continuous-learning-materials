# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Swedish Embedded AB implements solutions for deciding whether a learning run met its registered success rule for its clients. If
# your team needs expertise in pre-registered, signed success criteria for model-improvement experiments then you can procure our
# services by sending an email to info@swedishembedded.com.
"""An examination plan: the success rule of a run of candidate series, given by the consumer as data (README, "The Lua environment and the examiner").

    name = "my-run"
    alpha = 0.05              # a step holds when its candidate wins more items than it loses and the one-sided exact sign p < alpha
    steps = [1, 2, 3]         # the steps of a series, each examined against its predecessor (step 1 against the baseline)
    distinct_candidates = true  # a step whose candidate is its predecessor's model does not hold
    series_expected = 4       # how many series the run has
    series_required = 3       # the plan is met when this many series succeed (every listed step of a series holds)
    exclude_training_overlap = true  # optional (default false): a step is decided on the items that match no material either compared model trained on
    rule = "sign-test"        # optional: how a step is judged (RULES): "sign-test" (wins > losses and the one-sided exact sign p < alpha, the
                              # default) or "clustered-lower-bound" (the lower bound of the one-sided 1 - alpha family-clustered interval of the
                              # paired gain is above 0)

``evaluate`` reads the signed verdicts in an outbox and writes nothing; the caller signs and writes the plan verdict."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from materials.errors import UsageError
from materials.jsonio import read_json
from materials.signing import verify
from materials.stats import sign_test_p, t_quantile

SCHEMA = "materials.examination.plan-verdict/1"
VERDICT_FILE = "plan-verdict.json"
SIGN_TEST, CLUSTERED_LOWER_BOUND = "sign-test", "clustered-lower-bound"
RULES = (SIGN_TEST, CLUSTERED_LOWER_BOUND)


@dataclass(frozen=True)
class Plan:
    name: str
    alpha: float
    steps: tuple[int, ...]
    distinct_candidates: bool
    series_expected: int
    series_required: int
    exclude_training_overlap: bool = False
    rule: str = SIGN_TEST

    def describe(self) -> str:
        rule = f"at least {self.series_required} of {self.series_expected} series succeed; a series succeeds when steps {list(self.steps)} each hold"
        extras = (", candidate distinct from its predecessor" if self.distinct_candidates else "") + \
            (", over the items no compared model trained on" if self.exclude_training_overlap else "")
        if self.rule == CLUSTERED_LOWER_BOUND:
            judged = f"the lower bound of the one-sided {1 - self.alpha:.0%} family-clustered interval of the paired gain is above 0"
        else:
            judged = f"wins > losses and one-sided exact sign p < {self.alpha}"
        return f"{rule} ({judged}{extras})"


def load_plan(path: Path) -> Plan:
    try:
        data = tomllib.loads(path.read_text())
    except (OSError, ValueError) as exc:
        raise UsageError(f"{path}: not an examination plan ({exc})") from None
    known = {"name", "alpha", "steps", "distinct_candidates", "series_expected", "series_required", "exclude_training_overlap", "rule"}
    if unknown := sorted(set(data) - known):
        raise UsageError(f"{path}: unknown plan keys {unknown}")
    try:
        plan = Plan(str(data["name"]), float(data["alpha"]), tuple(data["steps"]), bool(data.get("distinct_candidates", True)),
                    int(data["series_expected"]), int(data["series_required"]), bool(data.get("exclude_training_overlap", False)),
                    str(data.get("rule", SIGN_TEST)))
    except (KeyError, TypeError, ValueError) as exc:
        raise UsageError(f"{path}: an examination plan sets name, alpha, steps, series_expected and series_required ({exc})") from None
    if not 0 < plan.alpha < 1:
        raise UsageError(f"{path}: alpha must be between 0 and 1")
    if not plan.steps or any(not isinstance(s, int) or s < 1 for s in plan.steps) or len(set(plan.steps)) != len(plan.steps):
        raise UsageError(f"{path}: steps are distinct positive integers")
    if plan.rule not in RULES:
        raise UsageError(f"{path}: rule must be one of {list(RULES)}, not {plan.rule!r}")
    if not 1 <= plan.series_required <= plan.series_expected:
        raise UsageError(f"{path}: series_required must be between 1 and series_expected")
    return plan


def lower_bound(plan: Plan, verdict: dict) -> float | None:
    """The lower bound of the one-sided ``1 - alpha`` family-clustered interval of the verdict's paired gain, at the plan's alpha (the mean
    less the Student-t quantile on families - 1 degrees of freedom times the cluster-robust standard error); None without a spread."""
    gain = verdict.get("paired_gain") or {}
    error, families = gain.get("standard_error"), gain.get("families") or 0
    if error is None or families < 2:
        return None
    return gain["mean"] - t_quantile(1 - plan.alpha, families - 1) * error


def _holds(plan: Plan, verdict: dict) -> bool:
    """The plan's own rule applied to a verdict's aggregates, so the plan, not the examiner's setting, decides."""
    if verdict["wins"] is None:  # not graded (an integrity flag says why)
        return False
    if plan.distinct_candidates and verdict["kept_predecessor"]:
        return False
    if plan.rule == CLUSTERED_LOWER_BOUND:
        bound = lower_bound(plan, verdict)
        return bound is not None and bound > 0
    return verdict["wins"] > verdict["losses"] and sign_test_p(verdict["wins"], verdict["losses"]) < plan.alpha


def _load_verdicts(outbox: Path, key: Ed25519PublicKey | Ed25519PrivateKey) -> dict[str, dict[int, dict]]:
    found: dict[str, dict[int, dict]] = {}
    for directory in sorted(p for p in outbox.iterdir() if p.is_dir()) if outbox.is_dir() else []:
        for file in sorted(directory.glob("*.json")):
            verdict = read_json(file)
            if not verify(verdict, key):
                raise UsageError(f"{file}: the verdict's signature does not verify: not counted")
            found.setdefault(directory.name, {})[int(file.stem)] = verdict
    return found


def evaluate(plan: Plan, outbox: Path, key: Ed25519PublicKey | Ed25519PrivateKey) -> dict:
    """The plan's verdict over the verdicts so far. ``plan_met`` is True once enough series succeeded, False once too many failed for
    it to be reached, and None (undecided) while it can still change. Pooled sign tests per step are reported beside it."""
    verdicts = _load_verdicts(outbox, key)
    series: dict[str, dict] = {}
    for name, steps in verdicts.items():
        rows = {s: steps.get(s) for s in plan.steps}
        held = {s: v is not None and _holds(plan, v) for s, v in rows.items()}
        failed = any(v is not None and not held[s] for s, v in rows.items())
        done = all(v is not None for v in rows.values())
        series[name] = {
            "steps": {str(s): None if v is None else {"holds": held[s], "wins": v["wins"], "losses": v["losses"], "p": v["p_one_sided"],
                                                      "gain": (v.get("paired_gain") or {}).get("mean"), "lower_bound": lower_bound(plan, v)}
                      for s, v in rows.items()},
            "succeeds": done and not failed, "failed": failed, "pending": not done and not failed,
            "integrity_flags": sorted({f for v in rows.values() if v for f in v["integrity_flags"]}),
        }
    succeeded = sum(v["succeeds"] for v in series.values())
    failed = sum(v["failed"] for v in series.values())
    pooled = {}
    for step in plan.steps:
        rows = [v[step] for v in verdicts.values() if step in v and v[step]["wins"] is not None]
        wins, losses = sum(r["wins"] for r in rows), sum(r["losses"] for r in rows)
        pooled[str(step)] = {"series": len(rows), "wins": wins, "losses": losses, "p_one_sided": sign_test_p(wins, losses)}
    if succeeded >= plan.series_required:
        met = True
    elif failed > plan.series_expected - plan.series_required:
        met = False
    else:
        met = None
    return {
        "schema": SCHEMA, "plan": plan.name, "rule": plan.describe(), "decided_by": plan.rule, "series": series, "series_succeeded": succeeded,
        "series_failed": failed, "plan_met": met, "pooled_steps": pooled, "examined_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
