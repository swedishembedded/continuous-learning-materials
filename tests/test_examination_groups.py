# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
"""Group comparisons: the mean share right of one group of candidates against another's, with an interval from a bootstrap over families
and candidates jointly, an equivalence margin, a family-clustered interval of the per-item group difference, strata and a similarity audit;
signed, aggregates only, item-level and per-family figures in the examiner's private directory."""

from __future__ import annotations

import json
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest

from materials.errors import UsageError
from materials.examination import groups, overlap
from materials.examination.examine import Examiner
from materials.examination.items import Collection
from materials.examination.protocols import load_declaration
from materials.signing import verify

KEY = Ed25519PrivateKey.from_private_bytes(b"k" * 32)  # a fixed test key; a real key is made by `python -m materials.examination keygen`
ROOT = Path(__file__).resolve().parents[1]
ITEMS = [{"id": str(n), "digest": f"d{n}", "family": f"f{n % 8}", "lineage": f"f{n % 8}", "instruction": f"What?\n\n```lua\nprint({n})\n```",
          "reference": str(n)} for n in range(80)]


def examiner(tmp_path: Path, right: dict[str, set[int]]) -> Examiner:
    """Models that answer exactly the item numbers in ``right[adapter digest]`` ("base" for the baseline)."""
    def measure(candidate: dict | None) -> dict:
        name = "base" if candidate is None else candidate["adapter_digest"]
        served = {"none" if candidate is None else "sha256:" + name: len(ITEMS)}
        return {"items": [{"id": i["id"], "digest": i["digest"], "outcome": "right" if n in right[name] else "wrong", "detail": ""}
                          for n, i in enumerate(ITEMS)],
                "serving": {"kv_cache": "f32", "base_digests": {"sha256:base": len(ITEMS)}, "adapter_digests": served, "unreported": 0}}

    collection = Collection("c", "predict", "e" * 64, ITEMS, "lua51", load_declaration(ROOT / "environments" / "predict"))
    return Examiner(collection, "direct-completion", tmp_path / "private", "b" * 64, KEY, measure, exclude_training_overlap=True)


def candidate(root: Path, series: str, step: int, digest: str, programs: list[str]) -> Path:
    directory = root / series / str(step)
    directory.mkdir(parents=True)
    (directory / "training-tasks.jsonl").write_text("".join(json.dumps({"program": p}) + "\n" for p in programs))
    path = directory / "candidate.json"
    path.write_text(json.dumps({"series": series, "step": step, "base": "b", "adapter": "/x/" + digest, "adapter_digest": digest, "proposer_commit": "s", "brain_commit": "b"}))
    return path


def plan(tmp_path: Path, text: str) -> groups.GroupPlan:
    path = tmp_path / "groups.toml"
    path.write_text(text)
    return groups.load_group_plan(path)


def test_the_bootstrap_interval_and_the_outcome_follow_the_margin() -> None:
    families = {str(n): f"f{n % 8}" for n in range(80)}
    ids = list(families)
    better = [{i: int(i) < 60 for i in ids} for _ in range(3)]
    worse = [{i: int(i) < 20 for i in ids} for _ in range(3)]
    same = [{i: int(i) < 40 for i in ids}, {i: int(i) < 40 for i in ids}]
    clear = groups.difference(better, worse, ids, families, 0.95, 0.02, 2000, 7)
    assert clear["difference"] == pytest.approx(0.5) and clear["interval"][0] > 0 and clear["outcome"] == "treatment_better"
    assert clear == groups.difference(better, worse, ids, families, 0.95, 0.02, 2000, 7)  # seeded: reproducible
    assert groups.difference(worse, better, ids, families, 0.95, 0.02, 2000, 7)["outcome"] == "control_better"
    tied = groups.difference(same, same, ids, families, 0.95, 0.02, 2000, 7)
    assert tied["outcome"] == "equivalent" and -0.02 <= tied["interval"][0] <= tied["interval"][1] <= 0.02
    assert clear["clustered"]["mean"] == pytest.approx(0.5) and clear["clustered"]["families"] == 8


def test_noise_between_candidates_widens_the_interval_until_it_is_inconclusive() -> None:
    families = {str(n): f"f{n % 8}" for n in range(80)}
    ids = list(families)
    spread = [{i: int(i) < k for i in ids} for k in (10, 30, 50, 70)]  # candidates of one group disagree a lot
    narrow = [{i: int(i) < 38 for i in ids} for _ in range(4)]
    result = groups.difference(spread, narrow, ids, families, 0.95, 0.02, 2000, 3)
    assert result["interval"][0] < 0 < result["interval"][1] and result["outcome"] == "inconclusive"


def test_a_group_plan_is_validated(tmp_path: Path) -> None:
    good = 'name = "g"\nmargin = 0.02\n[groups.a]\ncandidates = ["/x"]\n[groups.b]\nbaseline = true\n[[comparisons]]\nname = "p"\ntreatment = "a"\ncontrol = "b"\n'
    loaded = plan(tmp_path, good)
    assert (loaded.level, loaded.margin, loaded.groups["b"].baseline) == (0.95, 0.02, True)
    for bad in (good.replace('control = "b"', 'control = "zz"'), "unknown = 1\n" + good, good.replace("margin = 0.02", "margin = -1")):
        with pytest.raises(UsageError):
            plan(tmp_path, bad)


def test_a_group_verdict_is_signed_aggregate_only_excludes_every_material_and_keeps_families_private(tmp_path: Path) -> None:
    inbox = tmp_path / "in"
    a = [candidate(inbox, f"r{k}", 1, f"r{k}", ["print(1)"]) for k in range(2)]
    later = candidate(inbox, "r0", 2, "r0b", ["print(2)"])  # trained on top of r0/1: r0/1's material counts for it too
    c = [candidate(inbox, f"m{k}", 1, f"m{k}", ["print(3)"]) for k in range(2)]
    right = {"base": set(range(10)), "r0": set(range(50)), "r1": set(range(48)), "r0b": set(range(52)), "m0": set(range(30)), "m1": set(range(31))}
    ex = examiner(tmp_path, right)
    text = (f'name = "g"\nmargin = 0.02\nbootstrap = 500\nsimilarity = true\n[strata]\nbaseline = true\nfamilies = {{seen = ["f0", "f1"]}}\n'
            f'[groups.gen]\ncandidates = {json.dumps([str(later), str(a[1])])}\n[groups.ctl]\ncandidates = {json.dumps([str(p) for p in c])}\n'
            '[groups.base]\nbaseline = true\n[[comparisons]]\nname = "primary"\ntreatment = "gen"\ncontrol = "ctl"\n'
            '[[comparisons]]\nname = "over-base"\ntreatment = "ctl"\ncontrol = "base"\n')
    verdict = groups.compare(ex, plan(tmp_path, text))
    assert verify(verdict, KEY) and verdict["valid"] and verdict["schema"] == groups.SCHEMA
    primary = verdict["comparisons"]["primary"]
    assert primary["excluded"] == 3 and primary["compared"] == 77  # items 1, 2 (gen's two steps) and 3 (the controls')
    assert primary["outcome"] == "treatment_better" and primary["treatment_share"] > primary["control_share"]
    assert set(primary["strata"]) == {"baseline_right", "baseline_wrong", "seen", "rest"}
    assert primary["strata"]["baseline_right"]["items"] == 7  # items 0, 4..9: the baseline's right items, less the excluded
    assert verdict["comparisons"]["over-base"]["excluded"] == 1 and verdict["groups"]["base"]["candidates"] == 1
    assert verdict["similarity"]["items"] == 80 and verdict["similarity"]["max"] == 1.0
    document = json.dumps(verdict)
    assert '"f0"' not in document and "print(" not in document and '"right"' not in document
    report = json.loads((ex.private / "reports" / "g.json").read_text())
    assert report["families"]["f0"]["gen"]["right"] >= 1 and report["families"]["f0"]["items"] == 10


def test_family_set_marks_of_exam_items_become_strata(tmp_path: Path) -> None:
    marked = [{**item, "family_set": "v1" if n < 60 else "v2"} for n, item in enumerate(ITEMS)]
    ex = examiner(tmp_path, {"base": set(range(10)), "r0": set(range(80)), "m0": set(range(40))})
    ex.collection.items[:] = marked
    inbox = tmp_path / "in"
    a, c = candidate(inbox, "r0", 1, "r0", ["print(1)"]), candidate(inbox, "m0", 1, "m0", ["print(3)"])
    text = (f'name = "g"\nmargin = 0.02\nbootstrap = 200\n[strata]\nfamily_sets = true\n[groups.gen]\ncandidates = {json.dumps([str(a)])}\n'
            f'[groups.ctl]\ncandidates = {json.dumps([str(c)])}\n[[comparisons]]\nname = "p"\ntreatment = "gen"\ncontrol = "ctl"\n')
    strata = groups.compare(ex, plan(tmp_path, text))["comparisons"]["p"]["strata"]
    assert set(strata) == {"family_set:v1", "family_set:v2"}
    assert strata["family_set:v1"]["items"] + strata["family_set:v2"]["items"] == 78  # items 1 and 3 are excluded as training material
    assert strata["family_set:v2"]["difference"] == pytest.approx(1.0) and strata["family_set:v1"]["difference"] == pytest.approx(20 / 58)


def test_token_set_jaccard_finds_each_items_nearest_training_program(tmp_path: Path) -> None:
    material = tmp_path / "t.jsonl"
    material.write_text(json.dumps({"program": "print(1) -- a comment"}) + "\n" + json.dumps({"program": "local x = 2\nprint(x)"}) + "\n")
    comments = load_declaration(ROOT / "environments" / "predict").comment_patterns["lua51"]
    found = overlap.nearest_similarity([material], ITEMS[:3], comments)
    assert found[1] == 1.0 and 0 < found[0] < 1  # print(1) equals one program once its comment is gone; print(0) shares tokens only


def test_a_collection_of_several_languages_reads_each_items_comments_by_its_own_language(tmp_path: Path) -> None:
    patterns = load_declaration(ROOT / "environments" / "predict").comment_patterns
    items = [{"id": "0", "language": "lua51", "instruction": "```lua\nprint(1)\n```"},
             {"id": "1", "language": "python3", "instruction": "```python\nprint(2)\n```"}]
    material = tmp_path / "t.jsonl"
    material.write_text(json.dumps({"program": "-- c\nprint(1)"}) + "\n" + json.dumps({"program": "# c\nprint(2)"}) + "\n")
    assert overlap.matching_ids([material], items, patterns) == {"0", "1"}
    assert overlap.matching_ids([material], items, patterns["lua51"]) == {"0"}  # one language's pattern misreads the other's comments
    assert overlap.audit(material, items, patterns)["near_duplicates"] == 2
    assert overlap.nearest_similarity([material], items, patterns) == [1.0, 1.0]


def test_family_sets_of_four_languages_are_four_strata(tmp_path: Path) -> None:
    languages = ["lua51", "python3", "lua51-dialect-a", "lua51-dialect-b"]
    marked = [{**item, "family_set": languages[n % 4], "language": languages[n % 4]} for n, item in enumerate(ITEMS)]
    ex = examiner(tmp_path, {"base": set(range(10)), "r0": set(range(80)), "m0": set(range(40))})
    ex.collection.items[:] = marked
    inbox = tmp_path / "in"
    a, c = candidate(inbox, "r0", 1, "r0", ["print(1)"]), candidate(inbox, "m0", 1, "m0", ["print(3)"])
    text = (f'name = "g"\nmargin = 0.02\nbootstrap = 200\n[strata]\nfamily_sets = true\n[groups.gen]\ncandidates = {json.dumps([str(a)])}\n'
            f'[groups.ctl]\ncandidates = {json.dumps([str(c)])}\n[[comparisons]]\nname = "p"\ntreatment = "gen"\ncontrol = "ctl"\n')
    comparison = groups.compare(ex, plan(tmp_path, text))["comparisons"]["p"]
    assert set(comparison["strata"]) == {f"family_set:{language}" for language in languages}
    assert sum(stratum["items"] for stratum in comparison["strata"].values()) == comparison["compared"]


def _language_case() -> tuple[list[str], dict[str, str], dict[str, str]]:
    """Eight items of language A (one per family) and two of language B."""
    ids = [f"a{n}" for n in range(8)] + ["b0", "b1"]
    return ids, {i: f"fam-{i}" for i in ids}, {i: i[0].upper() for i in ids}


def test_language_weighting_differs_from_item_weighting_by_hand() -> None:
    ids, families, marks = _language_case()
    treatment = [{i: i[0] == "a" for i in ids}]  # right on all of A, none of B: 8/10 of the items, (1 + 0) / 2 of the languages
    control = [{i: i[0] == "b" for i in ids}]  # right on none of A, all of B: 2/10 of the items, (0 + 1) / 2 of the languages
    by_item = groups.difference(treatment, control, ids, families, 0.95, 0.02, 500, 3)
    by_language = groups.difference(treatment, control, ids, families, 0.95, 0.02, 500, 3, marks)
    assert by_item["difference"] == pytest.approx(0.6)
    assert (by_language["treatment_share"], by_language["control_share"], by_language["difference"]) == (0.5, 0.5, 0.0)
    assert by_language["interval"] == [0.0, 0.0] and by_language["outcome"] == "equivalent" and by_language["family_sets"] == 2
    assert by_language["clustered"] is None and "family_sets" in by_language["clustered_omitted"]


def test_a_language_is_resampled_within_itself_and_the_seed_fixes_the_interval() -> None:
    ids, families, marks = _language_case()
    treatment = [{i: n % 3 != 0 for n, i in enumerate(ids)}, {i: n % 2 == 0 for n, i in enumerate(ids)}]
    control = [{i: n % 4 == 0 for n, i in enumerate(ids)}]
    first = groups.difference(treatment, control, ids, families, 0.95, 0.02, 400, "s", marks)
    assert first == groups.difference(treatment, control, ids, families, 0.95, 0.02, 400, "s", marks)
    assert len({tuple(groups.difference(treatment, control, ids, families, 0.95, 0.02, 400, seed, marks)["interval"]) for seed in "stuvw"}) > 1
    low, high = first["interval"]
    assert low <= first["difference"] <= high  # the point estimate is the equally weighted mean, inside its interval
    assert first["treatment_share"] == pytest.approx(((sum(g[i] for g in treatment for i in ids if i[0] == "a") / 16) +
                                                     (sum(g[i] for g in treatment for i in ids if i[0] == "b") / 4)) / 2)


def test_a_plan_without_the_weight_option_is_the_item_weighted_plan_it_always_was(tmp_path: Path) -> None:
    base = '''name = "g"\nmargin = 0.02\nbootstrap = 200\n[groups.gen]\ncandidates = ["/x"]\n[groups.ctl]\ncandidates = ["/y"]\n[[comparisons]]\nname = "p"\ntreatment = "gen"\ncontrol = "ctl"\n'''
    default = plan(tmp_path, base)
    assert default.weight == "item" and "equally" not in default.describe()
    assert default.describe() == ("difference of the groups' mean share right; 95% interval from 200 bootstrap replicates resampling families and "
                                  "candidates within each group jointly; treatment_better when its lower bound is above 0, control_better when its "
                                  "upper bound is below 0, equivalent when it lies within +-0.02, else inconclusive; over the items no candidate "
                                  "of either group trained on")
    weighted = plan(tmp_path, 'weight = "family_set"\n' + base)
    assert "each family_set (language) weighted equally" in weighted.describe()
    with pytest.raises(UsageError, match="weight"):
        plan(tmp_path, 'weight = "tokens"\n' + base)


def test_a_comparison_over_a_combined_collection_is_language_weighted_when_the_plan_says_so(tmp_path: Path) -> None:
    languages = ["lua51", "python3", "lua51-dialect-a", "lua51-dialect-b"]
    marked = [{**item, "family_set": languages[0 if n < 50 else 1 + (n - 50) // 10]} for n, item in enumerate(ITEMS)]  # 50 / 10 / 10 / 10 items
    ex = examiner(tmp_path, {"base": set(), "r0": set(range(50)), "m0": set(range(50, 80))})
    ex.collection.items[:] = marked
    inbox = tmp_path / "in"
    a, c = candidate(inbox, "r0", 1, "r0", ["print(1)"]), candidate(inbox, "m0", 1, "m0", ["print(3)"])
    text = ('name = "g"\nmargin = 0.02\nbootstrap = 200\n{weight}[strata]\nfamily_sets = true\n'
            f'[groups.gen]\ncandidates = {json.dumps([str(a)])}\n[groups.ctl]\ncandidates = {json.dumps([str(c)])}\n'
            '[[comparisons]]\nname = "p"\ntreatment = "gen"\ncontrol = "ctl"\n')
    item = groups.compare(ex, plan(tmp_path, text.replace("{weight}", "")))
    language = groups.compare(ex, plan(tmp_path, text.replace("{weight}", 'weight = "family_set"\n')))
    one, four = item["comparisons"]["p"], language["comparisons"]["p"]
    assert set(four["strata"]) == set(one["strata"]) and four["strata"] == one["strata"]  # strata stay as they are
    # r0 answers all 50 lua51 items and none of the others, m0 the 30 others: by items 50/78 - 30/78 (minus the excluded), by language 1/4 - 3/4
    assert one["difference"] > 0 > four["difference"] and four["difference"] == pytest.approx(-0.5) and four["weight"] == "family_set"
    assert "equally" in language["rule"] and "equally" not in item["rule"] and "weight" not in one
