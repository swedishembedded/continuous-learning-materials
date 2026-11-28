# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Swedish Embedded AB implements solutions for building fresh, sealed program-output exams that no learner has seen for its clients.
# If your team needs expertise in seeded, interpreter-verified exam generation then you can procure our services by sending an
# email to info@swedishembedded.com.
"""The Lua 5.1 exam generator: seeded and deterministic, references derived by the pinned interpreter, every template valid,
no duplicates, any other interpreter refused, and the seed never written beside the exam."""

from __future__ import annotations

import hashlib
import json
import os
import random
import shutil
import stat
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

from predict import exam, generate, programs, programs_v2  # noqa: E402

LUA = Path(os.environ.get("PREDICT_LUA51") or shutil.which("lua5.1") or "lua5.1")
needs_lua = pytest.mark.skipif(not LUA.is_file() or not exam.is_pinned(LUA), reason="the pinned Lua 5.1.5 interpreter is not on this host")


def test_the_generator_has_at_least_fifty_families_and_drawing_is_deterministic_by_seed() -> None:
    assert len(programs.TEMPLATES) >= 50
    first = exam.draw(1234, per_family=3)
    assert first == exam.draw(1234, per_family=3)
    assert first != exam.draw(1235, per_family=3)
    assert {family for family, _ in first} == set(programs.TEMPLATES)
    assert all("```" not in code and "@" not in code for _, code in first)


@needs_lua
def test_every_template_yields_programs_the_pinned_interpreter_runs_deterministically(tmp_path: Path) -> None:
    for family, template in programs.TEMPLATES.items():
        rng = random.Random(f"test/{family}")
        for _ in range(12):
            code = template(rng)
            reference, why = exam.derive(str(LUA), code)
            assert why is None, f"{family}: {why}\n{code}"
            assert generate.normalise(reference)


@needs_lua
def test_an_exam_is_reproducible_has_no_duplicates_and_its_references_rederive(tmp_path: Path) -> None:
    one = exam.generate_exam(str(LUA), 99, tmp_path / "a", "mini", per_family=4)
    two = exam.generate_exam(str(LUA), 99, tmp_path / "b", "mini", per_family=4)
    file_a, file_b = tmp_path / "a" / "mini.jsonl", tmp_path / "b" / "mini.jsonl"
    assert file_a.read_bytes() == file_b.read_bytes() and one["exam_sha256"] == two["exam_sha256"]
    items = generate.load_exam(file_a)
    assert len(items) == one["items"] == 4 * len(programs.TEMPLATES) and one["families"] == len(programs.TEMPLATES)
    codes = [generate.program_of(i, "lua51") for i in items]
    assert len({exam.near(c) for c in codes}) == len(codes)  # no exact or layout-only duplicates
    for item, code in zip(items, codes, strict=True):  # the reference is what the pinned interpreter prints
        reference, why = exam.derive(str(LUA), code)
        assert why is None and reference == item["reference"]


@needs_lua
def test_the_seed_is_kept_only_in_its_private_file_and_never_beside_the_exam(tmp_path: Path) -> None:
    private = tmp_path / "private"
    private.mkdir(mode=0o700)
    seed_file = private / "seed"
    assert exam.main(["--interpreter", str(LUA), "--seed-file", str(seed_file), "--out", str(private / "exam"), "--name", "f",
                      "--per-family", "2"]) == 0
    seed = seed_file.read_text().strip()
    assert stat.S_IMODE(seed_file.stat().st_mode) == 0o600 and int(seed) > 0
    provenance = json.loads((private / "exam" / "f.provenance.json").read_text())
    assert provenance["seed"] is None and provenance["sealed"] is True and provenance["items"] == 2 * len(programs.TEMPLATES)
    for path in (private / "exam").rglob("*"):
        if path.is_file():
            assert seed not in path.read_text()
    collection = private / "exam" / "predict-f" / "collection.toml"
    assert provenance["exam_sha256"] in collection.read_text()
    again = tmp_path / "again"
    assert exam.main(["--interpreter", str(LUA), "--seed-file", str(seed_file), "--out", str(again), "--name", "f", "--per-family", "2"]) == 0
    assert (again / "f.jsonl").read_bytes() == (private / "exam" / "f.jsonl").read_bytes()  # the same seed file draws the same exam


def test_a_seed_file_others_can_read_is_refused(tmp_path: Path) -> None:
    shared = tmp_path / "shared"
    shared.mkdir(mode=0o755)
    with pytest.raises(SystemExit, match="private"):
        exam.read_or_draw_seed(shared / "seed")


@needs_lua
def test_an_interpreter_other_than_the_pinned_one_is_refused(tmp_path: Path) -> None:
    copy = tmp_path / "lua"
    shutil.copy(LUA, copy)
    with copy.open("ab") as f:
        f.write(b"\0")
    copy.chmod(0o700)
    with pytest.raises(SystemExit, match="sha256"):
        exam.generate_exam(str(copy), 1, tmp_path / "out", "x", per_family=1)
    with pytest.raises(SystemExit, match="pinned"):
        exam.generate_exam(sys.executable, 1, tmp_path / "out", "x", per_family=1)


@needs_lua
def test_a_nondeterministic_crashing_or_address_printing_program_has_no_reference() -> None:
    # each run waits for the next second to begin, so two runs one after the other always print different times
    assert "nondeterministic" in exam.derive(str(LUA), "local t = os.time()\nwhile os.time() == t do end\nprint(os.time())")[1]
    assert "exit" in exam.derive(str(LUA), "error('x')")[1]
    assert "address" in exam.derive(str(LUA), "print({})")[1]
    assert "address" in exam.derive(str(LUA), "print(io.stdout)")[1]
    assert "empty" in exam.derive(str(LUA), "local x = 1")[1]
    assert "long" in exam.derive(str(LUA), "for i = 1, 500 do print(i) end")[1]


# -- template sets (v1 frozen, v2 adds families no exam has examined) -------------------------------------------------------------------

TEST_SEED = 424242  # a fixed seed for the regression below; never an examiner's seed
V1_EXAM_SHA256 = "e83f860ff4acde9ec7df6c36bca1284608aa0f17b563b38c985a86c2031672aa"  # seed 424242, 3 per family, as drawn before the sets existed
V1_TEMPLATES_SHA256 = "96a73f2905c8800f2ea9c4c9486397a8bc39e1cae37124b6c30f4428d7db92f2"


def test_v2_adds_at_least_forty_distinct_families_to_the_frozen_78() -> None:
    assert len(programs.TEMPLATES) == 78 and len(programs_v2.TEMPLATES) >= 40
    assert not set(programs.TEMPLATES) & set(programs_v2.TEMPLATES)
    assert list(exam.family_set("v2").templates) == list(programs.TEMPLATES) + list(programs_v2.TEMPLATES)
    assert list(exam.family_set("v2-new-only").templates) == list(programs_v2.TEMPLATES)
    with pytest.raises(SystemExit, match="unknown family set"):
        exam.family_set("v3")


def test_a_family_draws_the_same_programs_in_every_set_that_holds_it() -> None:
    old = exam.draw(TEST_SEED, 3, "v1")
    assert [d for d in exam.draw(TEST_SEED, 3, "v2") if d[0] in programs.TEMPLATES] == old
    assert exam.draw(TEST_SEED, 3, "v2-new-only") == [d for d in exam.draw(TEST_SEED, 3, "v2") if d[0] in programs_v2.TEMPLATES]


def test_every_new_family_has_enough_distinct_programs_to_fill_a_full_share() -> None:
    items, rejected = exam.select(TEST_SEED, exam.DEFAULT_PER_FAMILY, lambda code: ("", None), "v2-new-only")  # raises when a family is too thin
    assert len(items) == exam.DEFAULT_PER_FAMILY * len(programs_v2.TEMPLATES)
    assert len({exam.near(generate.program_of(i, "lua51")) for i in items}) == len(items)
    assert all("```" not in i["instruction"].split("```lua", 1)[1].rsplit("```", 1)[0] and "@" not in i["instruction"] for i in items)


@needs_lua
def test_every_new_family_is_valid_deterministic_and_address_free_over_a_seed_sweep() -> None:
    for family, template in programs_v2.TEMPLATES.items():
        for seed in range(25):
            code = template(random.Random(f"sweep/{family}/{seed}"))
            assert code == template(random.Random(f"sweep/{family}/{seed}"))  # the same seed, the same program
            reference, why = exam.derive(str(LUA), code)
            assert why is None, f"{family}/{seed}: {why}\n{code}"


@needs_lua
def test_a_v1_exam_of_a_fixed_seed_is_byte_for_byte_what_it_was_before_the_sets(tmp_path: Path) -> None:
    provenance = exam.generate_exam(str(LUA), TEST_SEED, tmp_path, "t", per_family=3)
    assert provenance["exam_sha256"] == V1_EXAM_SHA256 and provenance["items"] == 3 * 78
    assert provenance["generator"]["templates_sha256"] == V1_TEMPLATES_SHA256 and provenance["generator"]["family_set"] == "v1"
    assert all("family_set" not in i for i in generate.load_exam(tmp_path / "t.jsonl"))


@needs_lua
def test_a_v2_exam_keeps_the_v1_items_marks_every_item_and_records_its_set(tmp_path: Path) -> None:
    both = exam.generate_exam(str(LUA), TEST_SEED, tmp_path / "v2", "t", per_family=2, families="v2")
    only = exam.generate_exam(str(LUA), TEST_SEED, tmp_path / "new", "t", per_family=2, families="v2-new-only")
    items = generate.load_exam(tmp_path / "v2" / "t.jsonl")
    assert both["items"] == 2 * (78 + len(programs_v2.TEMPLATES)) and only["items"] == 2 * len(programs_v2.TEMPLATES)
    assert {i["family_set"] for i in items} == {"v1", "v2"}
    assert all((i["family_set"] == "v1") == (i["family"] in programs.TEMPLATES) for i in items)
    old = exam.generate_exam(str(LUA), TEST_SEED, tmp_path / "old", "t", per_family=2)
    unmarked = [{k: v for k, v in i.items() if k != "family_set"} for i in items if i["family_set"] == "v1"]
    assert unmarked == generate.load_exam(tmp_path / "old" / "t.jsonl") and old["items"] == len(unmarked)
    assert len({exam.near(generate.program_of(i, "lua51")) for i in items}) == len(items)  # no duplicate across old and new families
    assert {i["family_set"] for i in generate.load_exam(tmp_path / "new" / "t.jsonl")} == {"v2"}
    sources = [programs, programs_v2]
    assert both["generator"] == {"version": exam.GENERATOR_VERSION, "family_set": "v2", "templates": 78 + len(programs_v2.TEMPLATES),
                                 "templates_sha256": hashlib.sha256(b"".join(Path(m.__file__).read_bytes() for m in sources)).hexdigest()}
    assert only["generator"]["family_set"] == "v2-new-only" and only["generator"]["templates_sha256"] == hashlib.sha256(
        Path(programs_v2.__file__).read_bytes()).hexdigest()
    assert len({both["generator"]["templates_sha256"], only["generator"]["templates_sha256"], old["generator"]["templates_sha256"]}) == 3


@needs_lua
def test_the_examination_collection_of_a_v2_exam_carries_the_family_set(tmp_path: Path) -> None:
    from materials.examination.items import load_collection

    exam.generate_exam(str(LUA), TEST_SEED, tmp_path, "t", per_family=1, families="v2")
    collection = load_collection(tmp_path / "predict-t", HERE.parents[1])
    assert {i["family_set"] for i in collection.items} == {"v1", "v2"} and len(collection.items) == 78 + len(programs_v2.TEMPLATES)
