# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
"""The examination plan: the success rule is data a consumer supplies; the examiner evaluates any such plan generically."""

from __future__ import annotations

import json
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest

from materials.errors import UsageError
from materials.examination import plan as plans
from materials.jsonio import dumps_pretty
from materials.signing import sign, verify

KEY = Ed25519PrivateKey.from_private_bytes(b"k" * 32)  # a fixed test key; a real key is made by `python -m materials.examination keygen`
TEXT = 'name = "t"\nalpha = 0.05\nsteps = [1, 2]\nseries_expected = 3\nseries_required = 2\n'


def plan_file(tmp_path: Path, text: str = TEXT) -> Path:
    path = tmp_path / "plan.toml"
    path.write_text(text)
    return path


def verdict(outbox: Path, series: str, step: int, wins: int, losses: int, *, kept: bool = False, flags: list[str] | None = None) -> None:
    from materials.stats import sign_test_p

    document = {"series": series, "step": step, "wins": wins, "losses": losses, "p_one_sided": sign_test_p(wins, losses),
                "kept_predecessor": kept, "integrity_flags": flags or []}
    (outbox / series).mkdir(parents=True, exist_ok=True)
    (outbox / series / f"{step}.json").write_bytes(dumps_pretty(sign(document, KEY)))


def test_a_plan_is_loaded_and_validated(tmp_path: Path) -> None:
    plan = plans.load_plan(plan_file(tmp_path))
    assert (plan.alpha, plan.steps, plan.series_required, plan.distinct_candidates) == (0.05, (1, 2), 2, True)
    for bad in (TEXT.replace("series_required = 2", "series_required = 4"), TEXT + "extra = 1\n", TEXT.replace("[1, 2]", "[1, 1]"), TEXT.replace("0.05", "1.5")):
        with pytest.raises(UsageError):
            plans.load_plan(plan_file(tmp_path, bad))


def test_the_plan_decides_what_holds_from_the_counts_not_from_the_examiners_setting(tmp_path: Path) -> None:
    verdict(tmp_path, "a", 1, 10, 1)  # p ~ 0.006
    verdict(tmp_path, "a", 2, 4, 1)   # p = 0.1875
    strict = plans.evaluate(plans.load_plan(plan_file(tmp_path)), tmp_path, KEY)
    assert strict["series"]["a"]["steps"]["1"]["holds"] and not strict["series"]["a"]["steps"]["2"]["holds"] and strict["series"]["a"]["failed"]
    loose = plans.evaluate(plans.load_plan(plan_file(tmp_path, TEXT.replace("0.05", "0.25"))), tmp_path, KEY)
    assert loose["series"]["a"]["succeeds"]


def test_met_is_undecided_until_it_cannot_change_and_pooled_tests_are_reported(tmp_path: Path) -> None:
    plan = plans.load_plan(plan_file(tmp_path))
    for series in ("a", "b"):
        verdict(tmp_path, series, 1, 10, 0)
        verdict(tmp_path, series, 2, 10, 0)
    verdict(tmp_path, "c", 1, 1, 9)
    result = plans.evaluate(plan, tmp_path, KEY)
    assert result["series_succeeded"] == 2 and result["series_failed"] == 1 and result["plan_met"] is True
    assert result["pooled_steps"]["1"]["series"] == 3 and result["pooled_steps"]["1"]["wins"] == 21
    pending_only = tmp_path / "p"
    verdict(pending_only, "a", 1, 10, 0)
    assert plans.evaluate(plan, pending_only, KEY)["plan_met"] is None  # one step in, nothing failed
    for series in ("a", "b"):
        verdict(pending_only, series, 1, 0, 9)
    assert plans.evaluate(plan, pending_only, KEY)["plan_met"] is False  # two of three failed: two cannot succeed


def test_a_kept_candidate_fails_its_step_only_when_the_plan_asks_for_distinct_candidates(tmp_path: Path) -> None:
    verdict(tmp_path, "a", 1, 10, 0, kept=True)
    assert not plans.evaluate(plans.load_plan(plan_file(tmp_path)), tmp_path, KEY)["series"]["a"]["steps"]["1"]["holds"]
    relaxed = plans.load_plan(plan_file(tmp_path, TEXT + "distinct_candidates = false\n"))
    assert plans.evaluate(relaxed, tmp_path, KEY)["series"]["a"]["steps"]["1"]["holds"]


def test_a_verdict_that_does_not_verify_is_refused(tmp_path: Path) -> None:
    verdict(tmp_path, "a", 1, 10, 0)
    path = tmp_path / "a" / "1.json"
    document = json.loads(path.read_text())
    document["wins"] = 99
    path.write_text(json.dumps(document))
    with pytest.raises(UsageError, match="signature"):
        plans.evaluate(plans.load_plan(plan_file(tmp_path)), tmp_path, KEY)


def test_the_plan_verdict_is_signed(tmp_path: Path) -> None:
    from materials.examination.candidates import write_plan_verdict

    verdict(tmp_path, "a", 1, 10, 0)
    written = write_plan_verdict(plans.load_plan(plan_file(tmp_path)), tmp_path, KEY)
    assert verify(written, KEY) and verify(json.loads((tmp_path / "plan-verdict.json").read_text()), KEY)


def test_a_plan_may_turn_on_the_exclusion_of_training_overlap(tmp_path: Path) -> None:
    assert not plans.load_plan(plan_file(tmp_path)).exclude_training_overlap
    on = plans.load_plan(plan_file(tmp_path, TEXT + "exclude_training_overlap = true\n"))
    assert on.exclude_training_overlap and "no compared model trained on" in on.describe()


def gained(outbox: Path, series: str, step: int, wins: int, losses: int, mean: float, error: float | None, families: int) -> None:
    """A verdict whose paired gain has this mean and family-clustered standard error."""
    from materials.stats import sign_test_p

    document = {"series": series, "step": step, "wins": wins, "losses": losses, "p_one_sided": sign_test_p(wins, losses), "kept_predecessor": False,
                "integrity_flags": [], "paired_gain": {"mean": mean, "standard_error": error, "families": families, "items": 1000}}
    (outbox / series).mkdir(parents=True, exist_ok=True)
    (outbox / series / f"{step}.json").write_bytes(dumps_pretty(sign(document, KEY)))


def test_a_plan_may_judge_steps_by_the_one_sided_lower_bound_of_the_clustered_gain(tmp_path: Path) -> None:
    from materials.stats import t_quantile

    one = 'name = "t"\nalpha = 0.05\nsteps = [1]\nseries_expected = 2\nseries_required = 1\n'
    gained(tmp_path, "a", 1, 40, 20, 0.02, 0.015, 50)   # sign test p ~ 0.007, but 0.02 - 1.68 * 0.015 < 0: the families disagree
    gained(tmp_path, "b", 1, 12, 6, 0.006, 0.002, 50)   # sign test p ~ 0.12, but the gain is consistent across families: lower bound > 0
    sign = plans.evaluate(plans.load_plan(plan_file(tmp_path, one)), tmp_path, KEY)
    clustered_plan = plans.load_plan(plan_file(tmp_path, one + 'rule = "clustered-lower-bound"\n'))
    clustered = plans.evaluate(clustered_plan, tmp_path, KEY)
    assert sign["decided_by"] == "sign-test" and clustered["decided_by"] == "clustered-lower-bound"
    assert sign["series"]["a"]["steps"]["1"]["holds"] and not sign["series"]["b"]["steps"]["1"]["holds"]
    assert not clustered["series"]["a"]["steps"]["1"]["holds"] and clustered["series"]["b"]["steps"]["1"]["holds"]
    row = clustered["series"]["a"]["steps"]["1"]
    assert row["lower_bound"] == pytest.approx(0.02 - t_quantile(0.95, 49) * 0.015) and row["gain"] == 0.02
    assert sign["series"]["b"]["steps"]["1"]["lower_bound"] > 0  # reported under either rule
    assert "lower bound" in clustered_plan.describe() and "95%" in clustered_plan.describe()


def test_the_clustered_rule_does_not_hold_without_a_spread_and_an_unknown_rule_is_refused(tmp_path: Path) -> None:
    one = 'name = "t"\nalpha = 0.05\nsteps = [1]\nseries_expected = 1\nseries_required = 1\nrule = "clustered-lower-bound"\n'
    gained(tmp_path, "a", 1, 10, 0, 0.5, None, 1)  # one family: no standard error, nothing can be said
    assert not plans.evaluate(plans.load_plan(plan_file(tmp_path, one)), tmp_path, KEY)["series"]["a"]["steps"]["1"]["holds"]
    with pytest.raises(UsageError, match="rule"):
        plans.load_plan(plan_file(tmp_path, one.replace("clustered-lower-bound", "vibes")))


def test_the_plan_verdict_may_be_written_beside_another_plans(tmp_path: Path) -> None:
    from materials.examination.candidates import write_plan_verdict

    verdict(tmp_path, "a", 1, 10, 0)
    write_plan_verdict(plans.load_plan(plan_file(tmp_path)), tmp_path, KEY, tmp_path / "plan-verdict-two.json")
    assert verify(json.loads((tmp_path / "plan-verdict-two.json").read_text()), KEY) and not (tmp_path / "plan-verdict.json").exists()
    assert list(plans.evaluate(plans.load_plan(plan_file(tmp_path)), tmp_path, KEY)["series"]) == ["a"]  # a plan verdict is not a series
