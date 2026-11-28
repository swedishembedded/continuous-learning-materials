# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
"""Examination: protocols, the overlap audit, private grades, signed aggregate verdicts, the examination of a series of candidates and the sign test."""

from __future__ import annotations

import hashlib
import json
import stat
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest

from materials.errors import UsageError
from materials.examination import overlap
from materials.examination.examine import Examiner, examine, grades_of, load_candidate, right_count
from materials.examination.items import Collection, load_collection
from materials.examination.protocols import DirectCompletion, Graded, description, load_declaration
from materials.jsonio import atomic_write_bytes, dumps_pretty
from materials.signing import verify
from materials.stats import paired_outcomes, sign_test_p

KEY = Ed25519PrivateKey.from_private_bytes(b"k" * 32)  # a fixed test key; a real key is made by `python -m materials.examination keygen`
ROOT = Path(__file__).resolve().parents[1]
ITEMS = [{"id": str(n), "digest": f"d{n}", "family": f"f{n % 5}", "lineage": f"f{n % 5}", "instruction": f"What does this print?\n\n```lua\nprint({n})\n```",
          "reference": str(n)} for n in range(40)]


def test_the_sign_test_is_the_one_sided_exact_binomial() -> None:
    assert sign_test_p(5, 0) == pytest.approx(1 / 32)
    assert sign_test_p(0, 0) == 1.0
    assert sign_test_p(8, 2) == pytest.approx((45 + 10 + 1) / 1024)
    assert sign_test_p(2, 8) > 0.9


def test_paired_outcomes_count_wins_and_losses_and_refuse_unpaired_grades() -> None:
    assert paired_outcomes([True, True, False, False], [True, False, True, False]) == (1, 1)
    with pytest.raises(ValueError):
        paired_outcomes([True], [True, False])


def test_the_predict_environment_declares_the_protocols_it_supports() -> None:
    declaration = load_declaration(ROOT / "environments" / "predict")
    assert declaration.supported == ("agent", "direct-completion") and declaration.normalise is not None


def test_direct_completion_reads_the_last_fenced_block_and_uses_the_collections_check() -> None:
    protocol = DirectCompletion(load_declaration(ROOT / "environments" / "predict"))
    right = lambda reply, reference: protocol.grade({"reference": reference}, reply).outcome == "right"  # noqa: E731
    assert right("so\n```\n1 2\n```\nno wait\n```lua\n3\t4\n```", "3 4")
    assert right("3\n\n4", "3\n4") and not right("3 4", "3\n4")
    body = protocol.request_body("m", "Q")
    assert body["chat_template_kwargs"] == {"enable_thinking": False} and body["temperature"] == 0.0 and len(body["messages"]) == 1
    assert body["messages"][0]["content"].startswith("Q")


def test_a_reply_the_token_cap_ended_is_graded_as_written_where_the_exam_says_so(tmp_path: Path) -> None:
    # The predict exam grades every reply as written (last fenced block, else the whole reply): a completion the token
    # cap ended is the model's answer, wrong unless it holds the right output, and never dropped from a comparison.
    predict = load_declaration(ROOT / "environments" / "predict")
    assert predict.truncated == "graded"
    protocol = DirectCompletion(predict)
    item = {"id": "i", "reference": "42\n"}
    assert protocol.grade(item, "local x = 1\nwhile true do", "length").outcome == "wrong"
    assert protocol.grade(item, "```\n42\n```\nand then it", "length").outcome == "right"
    assert description(predict)["truncated"] == "graded"
    # An environment that declares nothing keeps a cut reply a classified failure.
    env = tmp_path / "env"
    (env / "oracle").mkdir(parents=True)
    (env / "oracle" / "score.py").write_text("def normalise(text):\n    return text.split()\n")
    (env / "protocols.toml").write_text('supported = ["direct-completion"]\n[direct-completion]\nnormaliser = "oracle/score.py"\n')
    plain = load_declaration(env)
    assert plain.truncated == "failure" and description(plain)["truncated"] == "failure"
    assert DirectCompletion(plain).grade(item, "42", "length").outcome == "truncated"
    (env / "protocols.toml").write_text('supported = ["direct-completion"]\n[direct-completion]\nnormaliser = "oracle/score.py"\ntruncated = "kept"\n')
    with pytest.raises(UsageError):
        load_declaration(env)


def test_an_examiner_that_breaks_on_an_item_records_it_as_unclassified_and_drops_nothing() -> None:
    protocol = DirectCompletion(load_declaration(ROOT / "environments" / "predict"))
    items = [{"instruction": "a", "reference": "1"}, {"instruction": "b", "reference": "2"}]

    def ask(*args):
        if args[3]["instruction"] == "b":
            raise KeyError("choices")
        return Graded("right")

    assert [g.outcome for g in protocol.measure("u", "k", "m", items, ask_item=ask)] == ["right", "unclassified"]


def exam_collection(tmp_path: Path, extra: str = "") -> Path:
    """A collection of a small exam written to ``tmp_path``: the exam file, and the collection.toml that names it by path and sha256."""
    exam = tmp_path / "mini.jsonl"
    rows = [{"family": f"f{n % 3}", "instruction": f"What does this print?\n\n```lua\nprint({n})\n```", "reference": str(n)} for n in range(12)]
    exam.write_text("".join(json.dumps(r) + "\n" for r in rows))
    (tmp_path / "mini.provenance.json").write_text(json.dumps({"language": "lua51", "sealed": True}))
    collection = tmp_path / "predict-mini"
    collection.mkdir()
    (collection / "collection.toml").write_text(
        f'generator = "predict"\n[inputs]\nexam = "{exam}"\nexam_sha256 = "{hashlib.sha256(exam.read_bytes()).hexdigest()}"\n{extra}')
    return collection


def test_a_collection_loads_with_its_exam_digest_checked(tmp_path: Path) -> None:
    directory = exam_collection(tmp_path)
    collection = load_collection(directory, ROOT)
    assert collection.environment == "predict" and len(collection.items) == 12 and collection.language == "lua51" and collection.sealed
    assert len(load_collection(directory, ROOT, per_lineage=2).items) == 6  # three families of 4, two kept of each
    (tmp_path / "mini.jsonl").write_text("changed\n")
    with pytest.raises(UsageError, match="the exam changed"):
        load_collection(directory, ROOT)


def test_a_collection_that_selects_items_of_its_exam_is_refused_rather_than_examined_whole(tmp_path: Path) -> None:
    with pytest.raises(UsageError, match="per_family"):
        load_collection(exam_collection(tmp_path, "per_family = 3\n"), ROOT)


def test_overlap_counts_exact_and_near_duplicates_and_returns_only_counts(tmp_path: Path) -> None:
    tasks = tmp_path / "t.jsonl"
    rows = [
        {"program": "print(3)", "reference": "3"},                    # exact
        {"program": "print( 4 )  -- again\n", "reference": "4"},      # near: layout and a comment
        {"program": "print(99)", "reference": "99"},                  # fresh
        {"nothing": 1},                                               # unreadable
    ]
    tasks.write_text("".join(json.dumps(r) + "\n" for r in rows))
    comments = load_declaration(ROOT / "environments" / "predict").comment_patterns["lua51"]
    assert overlap.audit(tasks, ITEMS, comments) == {"records_checked": 4, "exact_matches": 1, "near_duplicates": 1, "unreadable": 1}


def examiner(tmp_path: Path, scores: dict[str, int]) -> Examiner:
    """An examiner whose models answer the first ``scores[adapter digest]`` items right ("base" for the baseline)."""
    measured: list[str] = []

    def measure(candidate: dict | None) -> dict:
        name = "base" if candidate is None else candidate["adapter_digest"]
        measured.append(name)
        served = {"none" if candidate is None or not candidate.get("adapter") else "sha256:" + name.removeprefix("sha256:"): len(ITEMS)}
        return {"items": [{"id": i["id"], "digest": i["digest"], "outcome": "right" if n < scores[name] else "wrong", "detail": ""} for n, i in enumerate(ITEMS)],
                "serving": {"kv_cache": "f32", "base_digests": {"sha256:base": len(ITEMS)}, "adapter_digests": served, "unreported": 0}}

    declaration = load_declaration(ROOT / "environments" / "predict")
    collection = Collection("c", "predict", "e" * 64, ITEMS, "lua51", declaration)
    made = Examiner(collection, "direct-completion", tmp_path / "private", "b" * 64, KEY, measure)
    object.__setattr__(made, "measured", measured)
    return made


def put(inbox: Path, series: str, step: int, digest: str | None, tasks: list[dict] | None = None) -> None:
    directory = inbox / series / str(step)
    directory.mkdir(parents=True)
    candidate = {"series": series, "step": step, "base": "Qwen/Qwen3-4B", "proposer_commit": "s", "brain_commit": "b"}
    if digest:
        candidate.update(adapter=f"/nonexistent/{digest}", adapter_digest=digest)
    (directory / "candidate.json").write_text(json.dumps(candidate))
    (directory / "training-tasks.jsonl").write_text("".join(json.dumps(t) + "\n" for t in tasks or [{"program": "print(777)"}]))


def step(ex: Examiner, tmp_path: Path, series: str, n: int) -> dict:
    """The verdict of step ``n`` of a series put in ``tmp_path / "in"``: against the previous step (step 1: the baseline), trained on
    its own material and every earlier step's."""
    inbox = tmp_path / "in"
    directory = inbox / series / str(n)
    predecessor = load_candidate(inbox / series / str(n - 1) / "candidate.json") if n > 1 else None
    earlier = [inbox / series / str(k) / "training-tasks.jsonl" for k in range(1, n)]
    verdict = examine(ex, load_candidate(directory / "candidate.json"), predecessor, directory / "training-tasks.jsonl", earlier)
    atomic_write_bytes(tmp_path / "out" / series / f"{n}.json", dumps_pretty(verdict))  # as the examiner writes it to --out
    return verdict


def test_a_verdict_is_signed_aggregate_only_and_compares_with_the_baseline(tmp_path: Path) -> None:
    ex = examiner(tmp_path, {"base": 5, "g1": 20})
    put(tmp_path / "in", "r0", 1, "g1")
    verdict = step(ex, tmp_path, "r0", 1)
    assert verify(verdict, KEY) and verdict["items_right"] == 20 and verdict["predecessor_items_right"] == 5
    assert (verdict["wins"], verdict["losses"], verdict["step_holds"]) == (15, 0, True) and verdict["integrity_flags"] == []
    assert verdict["predecessor"]["kind"] == "baseline" and verdict["paired_gain"]["mean"] == pytest.approx(15 / 40)
    on_disk = (tmp_path / "out" / "r0" / "1.json").read_text()
    assert "What does this print" not in on_disk and '"right"' not in on_disk and "print(" not in on_disk
    assert sorted(ex.measured) == ["base", "g1"]
    assert verdict["candidate"]["proposer_commit"] == "s" and verdict["candidate"]["brain_commit"] == "b"
    assert stat.S_IMODE((ex.private / "grades" / ("base-" + "b" * 12 + "-" + "e" * 12 + ".json")).stat().st_mode) == 0o600


def test_the_baseline_is_measured_once_and_a_kept_candidate_is_not_measured_again(tmp_path: Path) -> None:
    ex = examiner(tmp_path, {"base": 5, "g1": 20})
    for series in ("r0", "r1"):
        put(tmp_path / "in", series, 1, "g1")
        step(ex, tmp_path, series, 1)
    assert ex.measured.count("base") == 1
    put(tmp_path / "in", "r0", 2, "g1")  # the adapter did not change: step 2 is its predecessor's model
    kept = step(ex, tmp_path, "r0", 2)
    assert kept["kept_predecessor"] and not kept["step_holds"] and ex.measured.count("g1") == 2


def test_stored_grades_are_measured_again_when_the_protocols_terms_change(tmp_path: Path) -> None:
    import dataclasses

    ex = examiner(tmp_path, {"base": 5})
    grades_of(ex, None)
    grades_of(ex, None)
    assert ex.measured == ["base"]
    # The same exam, build and protocol name, but the exam now grades cut replies as failures: the stored grades no longer apply.
    changed = dataclasses.replace(ex.collection.declaration, truncated="failure")
    object.__setattr__(ex, "collection", dataclasses.replace(ex.collection, declaration=changed))
    grades_of(ex, None)
    assert ex.measured == ["base", "base"]


def test_stored_grades_are_not_reused_for_a_different_candidate_under_the_same_name(tmp_path: Path) -> None:
    ex = examiner(tmp_path, {"base": 5, "g1": 20, "g1b": 30})
    first = {"series": "r0", "step": 1, "adapter": "/x", "adapter_digest": "g1"}
    second = {"series": "r0", "step": 1, "adapter": "/x", "adapter_digest": "g1b"}
    assert right_count(grades_of(ex, first)) == 20 and right_count(grades_of(ex, second)) == 30


def test_overlap_with_the_collection_is_an_integrity_flag_with_counts_only(tmp_path: Path) -> None:
    ex = examiner(tmp_path, {"base": 5, "g1": 20})
    put(tmp_path / "in", "r0", 1, "g1", [{"program": "print(3)"}, {"program": "print(500)"}])
    verdict = step(ex, tmp_path, "r0", 1)
    assert verdict["integrity_flags"] == ["training_material_overlaps_collection"] and verdict["overlap"]["exact_matches"] == 1


def test_a_candidate_names_its_position_or_its_digest(tmp_path: Path) -> None:
    bad = tmp_path / "c.json"
    bad.write_text("{}")
    with pytest.raises(UsageError):
        load_candidate(bad)


def test_a_candidate_without_the_commits_that_built_it_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "c.json"
    for missing in ("proposer_commit", "brain_commit"):
        candidate = {"series": "r0", "step": 1, "proposer_commit": "p", "brain_commit": "b"}
        del candidate[missing]
        path.write_text(json.dumps(candidate))
        with pytest.raises(UsageError, match=missing):
            load_candidate(path)
    path.write_text(json.dumps({"series": "r0", "step": 1, "builder_commit": "p", "brain_commit": "b"}))
    with pytest.raises(UsageError, match="proposer_commit"):
        load_candidate(path)


def test_only_the_direct_completion_protocol_is_examined_here(tmp_path: Path) -> None:
    ex = examiner(tmp_path, {"base": 0})
    with pytest.raises(UsageError, match="agent protocol"):
        Examiner(ex.collection, "agent", ex.private, "b" * 64, KEY, ex.measure_model)
    with pytest.raises(UsageError, match="unknown protocol"):
        Examiner(ex.collection, "chat", ex.private, "b" * 64, KEY, ex.measure_model)


def test_the_served_model_is_found_by_the_candidates_adapter_digest_or_the_base_id() -> None:
    import pytest
    from materials.errors import UsageError
    from materials.examination.serving import model_id

    listed = [
        {"id": "Qwen/Qwen3-4B"},
        {"id": "Qwen/Qwen3-4B:learner:candidate:run", "adapter": {"id": "Qwen/Qwen3-4B:learner:candidate:run", "digest": "sha256:aa", "version": 1}},
        {"id": "Qwen/Qwen3.8-27B-FP8"},
        {"id": "brain/qwen3"},
    ]
    assert model_id(listed, {"adapter_digest": "sha256:aa"}) == "Qwen/Qwen3-4B:learner:candidate:run"
    assert model_id(listed, {"adapter_digest": "aa"}) == "Qwen/Qwen3-4B:learner:candidate:run"
    assert model_id(listed, {"base": "Qwen/Qwen3-4B"}) == "Qwen/Qwen3-4B"
    with pytest.raises(UsageError):
        model_id(listed, {"adapter_digest": "sha256:bb"})  # the candidate is not served: refused, never guessed
    with pytest.raises(UsageError):
        model_id(listed, {})


def excluding(ex: Examiner) -> Examiner:
    made = Examiner(ex.collection, ex.protocol, ex.private, ex.brain_digest, KEY, ex.measure_model, exclude_training_overlap=True)
    object.__setattr__(made, "measured", ex.measured)
    return made


def test_exclusion_is_off_by_default_and_overlap_is_then_only_flagged(tmp_path: Path) -> None:
    ex = examiner(tmp_path, {"base": 5, "g1": 20})
    put(tmp_path / "in", "r0", 1, "g1", [{"program": "print(3)"}])
    verdict = step(ex, tmp_path, "r0", 1)
    assert verdict["exclusion"] is None and verdict["wins"] == 15


def test_exact_and_normalised_matches_of_the_training_material_leave_the_comparison(tmp_path: Path) -> None:
    ex = excluding(examiner(tmp_path, {"base": 5, "g1": 20}))
    # items 10 and 12 are wins for g1 (index 5..19); 30 is right for neither; items 10 by exact, 12 by comments and layout
    put(tmp_path / "in", "r0", 1, "g1", [{"program": "print(10)"}, {"program": "print( 12 ) -- c"}, {"program": "print(30)"}, {"program": "other()"}])
    verdict = step(ex, tmp_path, "r0", 1)
    assert verify(verdict, KEY)
    assert verdict["exclusion"]["excluded"] == 3 and verdict["exclusion"]["compared"] == 37
    assert (verdict["wins"], verdict["losses"], verdict["items_right"], verdict["predecessor_items_right"]) == (13, 0, 18, 5)
    unexcluded = verdict["exclusion"]["unexcluded"]
    assert (unexcluded["wins"], unexcluded["items_right"]) == (15, 20) and verdict["paired_gain"]["mean"] == pytest.approx(13 / 37)
    assert verdict["collection"]["items"] == 40 and verdict["integrity_flags"] == ["training_material_overlaps_collection"]
    text = (tmp_path / "out" / "r0" / "1.json").read_text()
    assert "print(" not in text and '"right"' not in text


def test_a_series_material_is_cumulative_and_the_baseline_has_none(tmp_path: Path) -> None:
    ex = excluding(examiner(tmp_path, {"base": 0, "g1": 10, "g2": 20}))
    put(tmp_path / "in", "r0", 1, "g1", [{"program": "print(1)"}])
    put(tmp_path / "in", "r0", 2, "g2", [{"program": "print(15)"}])
    first, second = step(ex, tmp_path, "r0", 1), step(ex, tmp_path, "r0", 2)
    assert first["exclusion"]["excluded"] == 1  # step 1 against the baseline: only its own material
    # step 2 drops its own item 15 (a win) and step 1's item 1 (right for neither: g1 and g2 both answer it)
    assert second["exclusion"]["excluded"] == 2 and (second["wins"], second["losses"]) == (9, 0)
    assert second["exclusion"]["unexcluded"]["wins"] == 10


def test_an_absent_material_file_is_flagged_when_exclusion_is_on(tmp_path: Path) -> None:
    ex = excluding(examiner(tmp_path, {"base": 5, "g1": 20}))
    put(tmp_path / "in", "r0", 1, "g1")
    (tmp_path / "in" / "r0" / "1" / "training-tasks.jsonl").unlink()
    verdict = step(ex, tmp_path, "r0", 1)
    assert "training_material_incomplete_for_exclusion" in verdict["integrity_flags"] and verdict["exclusion"]["excluded"] == 0


def test_excluding_every_item_leaves_nothing_to_compare_and_nothing_holds(tmp_path: Path) -> None:
    ex = excluding(examiner(tmp_path, {"base": 5, "g1": 20}))
    put(tmp_path / "in", "r0", 1, "g1", [{"program": f"print({n})"} for n in range(40)])
    verdict = step(ex, tmp_path, "r0", 1)
    assert verdict["exclusion"]["compared"] == 0 and verdict["wins"] == 0 and verdict["paired_gain"] is None and not verdict["step_holds"]


def test_the_paired_gain_carries_its_standard_error_and_one_sided_lower_bound(tmp_path: Path) -> None:
    from materials.stats import t_quantile

    ex = examiner(tmp_path, {"base": 5, "g1": 23})  # 18 wins over five families, unevenly: a spread to estimate
    put(tmp_path / "in", "r0", 1, "g1")
    gain = step(ex, tmp_path, "r0", 1)["paired_gain"]
    assert gain["standard_error"] > 0 and gain["families"] == 5
    assert gain["one_sided_lower"] == pytest.approx(gain["mean"] - t_quantile(1 - ex.alpha, 4) * gain["standard_error"])


def test_a_candidate_is_compared_with_any_named_predecessor_and_both_materials_are_excluded(tmp_path: Path) -> None:
    ex = excluding(examiner(tmp_path, {"base": 0, "c3": 20, "m": 10}))
    champion = {"series": "r0", "step": 3, "base": "Qwen/Qwen3-4B", "adapter": "/x/c3", "adapter_digest": "c3"}
    control = {"series": "m0", "step": 1, "base": "Qwen/Qwen3-4B", "adapter": "/x/m", "adapter_digest": "m"}
    own, earlier, theirs = (tmp_path / f"{n}.jsonl" for n in ("own", "earlier", "theirs"))
    own.write_text(json.dumps({"program": "print(12)"}) + "\n")      # a win of the champion
    earlier.write_text(json.dumps({"program": "print(13)"}) + "\n")  # trained on by an earlier step of the champion's series
    theirs.write_text(json.dumps({"program": "print(3)"}) + "\n")    # trained on by the control (both answer it)
    verdict = examine(ex, champion, control, own, [earlier], predecessor_material=[theirs])
    assert verify(verdict, KEY) and verdict["valid"]
    assert verdict["predecessor"] == {"kind": "candidate", "adapter_digest": "m", "series": "m0", "step": 1}
    assert (verdict["series"], verdict["step"], verdict["kept_predecessor"]) == ("r0", 3, False)
    assert verdict["exclusion"]["excluded"] == 3 and (verdict["wins"], verdict["losses"]) == (8, 0)
    reverse = examine(ex, control, champion, theirs, predecessor_material=[own, earlier])  # the opposite direction, by the same rules
    assert (reverse["wins"], reverse["losses"], reverse["exclusion"]["excluded"]) == (0, 8, 3)
    assert ex.measured.count("c3") == 1 and ex.measured.count("m") == 1  # each model measured once, whichever side it is on


def test_a_sampling_variant_is_recorded_and_a_majority_of_samples_is_graded() -> None:
    from materials.examination.protocols import Sampling

    predict = load_declaration(ROOT / "environments" / "predict")
    assert description(predict) == description(predict, Sampling())  # the registered protocol's terms do not change
    variant = Sampling(thinking=True, samples=4, temperature=1.0, max_tokens=8192)
    terms = description(predict, variant)
    assert (terms["thinking"], terms["completions_per_item"], terms["temperature"], terms["max_tokens"], terms["aggregate"]) == ("on", 4, 1.0, 8192, "majority")
    protocol = DirectCompletion(predict, variant)
    body = protocol.request_body("m", "Q")
    assert body["chat_template_kwargs"] == {"enable_thinking": True} and body["temperature"] == 1.0 and body["max_tokens"] == 8192
    item = {"instruction": "q", "reference": "4"}
    graded = protocol.majority(item, [protocol.sample_answer(item, r) for r in ("```\n4\n```", "```\n3\n```", "```\n 4 \n```", "```\n5\n```")])
    assert graded.outcome == "right"
    tie = protocol.majority(item, [protocol.sample_answer(item, r) for r in ("```\n3\n```", "```\n4\n```")])
    assert tie.outcome == "wrong"  # a tie goes to the answer given first
    with pytest.raises(UsageError):
        Sampling(samples=0)


def sealed(ex: Examiner) -> Examiner:
    import dataclasses

    object.__setattr__(ex, "collection", dataclasses.replace(ex.collection, sealed=True))
    return ex


def test_the_first_verdict_over_a_sealed_exam_burns_it_for_its_pair_and_every_later_one_says_so(tmp_path: Path) -> None:
    ex = sealed(examiner(tmp_path, {"base": 5, "g1": 20, "g2": 25}))
    first = examine(ex, {"series": "r0", "step": 1, "adapter": "/x", "adapter_digest": "g1"}, None)
    assert verify(first, KEY) and first["burn"]["exam_sha256"] == "e" * 64
    assert (first["burn"]["candidate"], first["burn"]["predecessor"]) == ("g1", None)
    again = examine(ex, {"series": "r0", "step": 1, "adapter": "/x", "adapter_digest": "g1"}, None)
    assert again["burn"] == first["burn"], "the same pair examined again finds its own burn"
    later = examine(ex, {"series": "r0", "step": 2, "adapter": "/x", "adapter_digest": "g2"}, {"adapter": "/x", "adapter_digest": "g1"})
    assert verify(later, KEY) and later["burn"] == first["burn"], "another pair learns the exam was burned before it"
    record = ex.private / "burns" / ("e" * 64 + ".json")
    assert stat.S_IMODE(record.stat().st_mode) == 0o600


def test_a_verdict_over_public_material_burns_nothing(tmp_path: Path) -> None:
    ex = examiner(tmp_path, {"base": 5, "g1": 20})
    verdict = examine(ex, {"series": "r0", "step": 1, "adapter": "/x", "adapter_digest": "g1"}, None)
    assert verdict["burn"] is None and not (ex.private / "burns").exists()
