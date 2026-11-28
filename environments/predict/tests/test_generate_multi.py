# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Swedish Embedded AB implements solutions for building fresh, sealed program-output exams across several languages that no learner has seen
# for its clients. If your team needs expertise in seeded, interpreter-verified exam generation then you can procure our services by
# sending an email to info@swedishembedded.com.
"""The multi-language exam generator: Python 3 and counterfactual Lua 5.1 dialects, pinned by sha256, sandboxed, deterministic by seed,
deduplicated, marked with ``family_set`` and byte-compatible with the Lua 5.1 exams drawn before it."""

from __future__ import annotations

import hashlib
import json
import os
import random
import shutil
import re
import stat
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

from materials.examination.items import MULTI_LANGUAGE, load_collection  # noqa: E402
from predict import exam, generate, multi, programs, programs_dialect, programs_python, programs_v2, sandbox  # noqa: E402

PYTHON = Path("/usr/bin/python3")
LUA = Path(os.environ.get("PREDICT_LUA51") or shutil.which("lua5.1") or "lua5.1")
needs_python = pytest.mark.skipif(not PYTHON.is_file() or not sandbox.supported(), reason="no /usr/bin/python3 or no sandbox on this host")
needs_lua = pytest.mark.skipif(not LUA.is_file() or not exam.is_pinned(LUA), reason="the pinned Lua 5.1.5 interpreter is not on this host")
TEST_SEED = 424242  # a fixed seed for the tests; never an examiner's seed
DIALECTS = ("lua51-dialect-a", "lua51-dialect-b")
DIALECT_HOME = Path(os.environ.get("PREDICT_DIALECTS", "/nonexistent"))  # a directory of <dialect>/bin/lua, the dialects' interpreters
BANNERS = {"lua51-dialect-a": "Lua 5.1.5-plus-concat  Copyright (C) 1994-2012 Lua.org, PUC-Rio",
           "lua51-dialect-b": "Lua 5.1.5-zero-index  Copyright (C) 1994-2012 Lua.org, PUC-Rio"}  # what the documented dialects' interpreters print
DOCUMENTED = {"lua51-dialect-a": "plus-concat", "lua51-dialect-b": "zero-index"}
needs_dialects = pytest.mark.skipif(not all((DIALECT_HOME / d / "bin" / "lua").is_file() for d in DOCUMENTED.values()),
                                    reason="the dialect interpreters are not given ($PREDICT_DIALECTS)")
# Seed 424242, 3 per family, drawn by the generator before languages existed (set v2: v1 plus programs_v2): the sets it draws must not move.
V2_EXAM_SHA256 = "528a6b3cd94447a70988eaa2bd15a6e4045eaa65a6f111a5851d6b0cf6730d68"
V1_EXAM_SHA256 = "e83f860ff4acde9ec7df6c36bca1284608aa0f17b563b38c985a86c2031672aa"


@pytest.fixture
def stub(tmp_path: Path) -> str:
    """A stand-in interpreter for a dialect: prints a banner for ``-v`` and, for ``-``, a line derived from the program on standard input."""
    path = tmp_path / "stub-lua"
    path.write_text(f"#!{sys.executable}\nimport hashlib, sys\nif sys.argv[1:] == ['-v']:\n    print('Lua 5.1.5 stub')\n"
                    "else:\n    print(hashlib.sha256(sys.stdin.read().encode()).hexdigest()[:12])\n")
    path.chmod(0o755)
    return str(path)


def test_each_language_has_at_least_forty_families_with_names_that_carry_the_language() -> None:
    assert len(programs_python.TEMPLATES) >= 40
    for name in ("python3", *DIALECTS):
        lang = multi.language(name, BANNERS.get(name, ""))
        assert len(lang.templates) >= 40 and all(f.startswith(name + ".") for f in lang.templates)
    for name, documented in DOCUMENTED.items():
        families = multi.language(name, BANNERS[name]).templates
        assert len(programs_dialect.RULES[documented]) >= 12 and {f"{name}.rule.{f}" for f in programs_dialect.RULES[documented]} <= set(families)
        assert len([f for f in families if ".rule." not in f]) >= 40  # ordinary families the rules leave alone
    assert not set(multi.language("lua51-dialect-a", BANNERS["lua51-dialect-a"]).templates) & set(multi.language("lua51-dialect-b").templates)
    assert not any(".rule." in f for f in multi.language("lua51-dialect-a", "Lua 5.1.5 stub").templates)  # a banner that names no documented dialect: ordinary only


def test_the_ordinary_families_of_a_dialect_never_touch_its_changed_rules() -> None:
    concat = programs_dialect.ordinary("plus-concat")
    zero = programs_dialect.ordinary("zero-index")
    assert 40 <= len(concat) < len({**programs.TEMPLATES, **programs_v2.TEMPLATES}) and 40 <= len(zero)
    operator, positional = re.compile(r"(?<!\.)\.\.(?!\.)"), re.compile(r"\b(sub|byte|find|match)\b")
    for family, template in concat.items():  # the real interpreters run every draw in the seed sweep; here, only the cheap static facts
        assert not any(operator.search(template(random.Random(f"ordinary/{family}/{seed}"))) for seed in range(20)), family
    for family, template in zero.items():
        assert not any(positional.search(template(random.Random(f"ordinary/{family}/{seed}"))) for seed in range(20)), family
    assert programs_dialect.documented_dialect("Lua 5.1.5-plus-concat  Copyright") == "plus-concat"
    assert programs_dialect.documented_dialect("Lua 5.1.5") is None


def test_drawing_is_deterministic_by_seed_and_each_language_and_dialect_draws_its_own_programs() -> None:
    names = ["python3", *DIALECTS]
    first = multi.draw(TEST_SEED, 3, names, BANNERS)
    assert first == multi.draw(TEST_SEED, 3, names, BANNERS) and first != multi.draw(TEST_SEED + 1, 3, names, BANNERS)
    assert {family.split(".")[0] for family, _ in first} == set(names)
    by_dialect = [{code for family, code in first if family.startswith(d + ".")} for d in DIALECTS]
    same = [{c for f, c in multi.draw(TEST_SEED, 3, [d], {d: ""}) if f.startswith(d + ".")} for d in DIALECTS]  # one pool, two labels, two streams
    assert len(same[0] & same[1]) < len(same[0]) / 2  # (a template with no random literal repeats its program)
    assert all(not any(".rule." in f for f, _ in multi.draw(TEST_SEED, 1, [d])) for d in DIALECTS)
    assert all("```" not in code for _, code in first)
    assert not any(re.search(r"\$\w+\$", code) for family, code in first if family.startswith("python3."))  # every placeholder was filled
    assert multi.draw(TEST_SEED, 3, ["python3"]) == [d for d in first if d[0].startswith("python3.")]  # a language's draw does not depend on the others


@pytest.mark.parametrize("name", ["python3", *DIALECTS])
def test_every_family_has_enough_distinct_programs_to_fill_a_full_share_and_none_repeats(name: str) -> None:
    lang = multi.language(name, BANNERS.get(name, ""))
    items, rejected = multi.select(TEST_SEED, exam.DEFAULT_PER_FAMILY, [lang], lambda _l, _c: ("", None))  # raises when a family is too thin
    assert len(items) == exam.DEFAULT_PER_FAMILY * len(lang.templates)
    keys = {multi.near_form(generate.program_of(i, name), lang.comments) for i in items}
    assert len(keys) == len(items) and all(i["family_set"] == name for i in items)


@needs_python
def test_every_python_family_is_valid_deterministic_and_address_free_over_a_seed_sweep() -> None:
    for family, template in programs_python.TEMPLATES.items():
        for seed in range(5):
            code = template(random.Random(f"sweep/{family}/{seed}"))
            assert code == template(random.Random(f"sweep/{family}/{seed}"))
            reference, why = exam.derive(str(PYTHON), code, "python3")
            assert why is None, f"{family}/{seed}: {why}\n{code}"


@needs_dialects
def test_every_dialect_family_runs_on_its_own_interpreter_over_a_seed_sweep() -> None:
    for label, documented in DOCUMENTED.items():
        interpreter = str(DIALECT_HOME / documented / "bin" / "lua")
        lang = multi.language(label, multi.banner_of(label, interpreter))
        assert programs_dialect.documented_dialect(multi.banner_of(label, interpreter)) == documented
        for family, template in lang.templates.items():
            for seed in range(3):
                code = template(random.Random(f"sweep/{family}/{seed}"))
                reference, why = exam.derive(interpreter, code, label)
                assert why is None, f"{family}/{seed}: {why}\n{code}"


@needs_dialects
def test_the_rule_families_print_what_the_documented_rules_say() -> None:
    plus, zero = (str(DIALECT_HOME / d / "bin" / "lua") for d in ("plus-concat", "zero-index"))
    assert exam.derive(plus, 'print("1" + "2", "a" + "b" + "c", loadstring("return 1 .. 2") == nil)', "lua51-dialect-a")[0] == "12\tabc\ttrue"
    assert exam.derive(zero, 'local s = "hello"\nprint(s:sub(0, 1), #s, s:find("l"), s:match("()ll()"))', "lua51-dialect-b")[0] == "he\t4\t2\t2\t4"


@needs_lua
def test_the_ordinary_families_of_a_dialect_run_on_stock_lua_too() -> None:
    for label in DIALECTS:  # an interpreter that names no documented dialect: the base interpreter stands in for it
        for family, template in multi.language(label, "").templates.items():
            for seed in range(1):
                code = template(random.Random(f"sweep/{family}/{seed}"))
                reference, why = exam.derive(str(LUA), code, label)
                assert why is None, f"{family}/{seed}: {why}\n{code}"


@needs_python
def test_python_reprs_with_an_address_and_unbounded_or_failing_programs_have_no_reference() -> None:
    py = str(PYTHON)
    assert exam.derive(py, "print(object())", "python3")[1].startswith("address")
    assert exam.derive(py, "def f(): pass\nprint(f)", "python3")[1].startswith("address")
    assert exam.derive(py, "import os\nprint(os.getpid())", "python3")[1].startswith("nondeterministic")
    assert exam.derive(py, "raise SystemExit(3)", "python3")[1].startswith("exit")
    assert exam.derive(py, "pass", "python3")[1].startswith("empty")
    assert exam.derive(py, "print('x' * 2000)", "python3")[1].startswith("long")
    assert exam.derive(py, "x = bytearray(2 << 30)\nprint(1)", "python3")[1].startswith("exit")  # the memory limit


@needs_python
def test_a_program_cannot_open_an_internet_socket() -> None:
    code = "import socket\ntry:\n    socket.socket(socket.AF_INET, socket.SOCK_STREAM)\nexcept OSError as e:\n    print('blocked', e.errno)\n"
    assert exam.derive(str(PYTHON), code, "python3") == ("blocked 1", None)
    assert exam.derive(str(PYTHON), "import socket\nsocket.socketpair()\nprint('unix ok')", "python3") == ("unix ok", None)


def _draw(tmp_path: Path, stub_path: str, per_family: int = 2, name: str = "m") -> dict:
    chosen = multi.parse_languages(["python3", f"lua51-dialect-a={stub_path}", f"lua51-dialect-b={stub_path}"])
    return multi.generate_multi(chosen, TEST_SEED, tmp_path, name, per_family)


@needs_python
def test_a_multi_language_exam_is_reproducible_marked_and_pinned(tmp_path: Path, stub: str) -> None:
    one, two = _draw(tmp_path / "a", stub), _draw(tmp_path / "b", stub)
    assert (tmp_path / "a" / "m.jsonl").read_bytes() == (tmp_path / "b" / "m.jsonl").read_bytes() and one["exam_sha256"] == two["exam_sha256"]
    rows = [json.loads(line) for line in (tmp_path / "a" / "m.jsonl").read_text().splitlines()]
    counts = {n: len(multi.language(n).templates) * 2 for n in ("python3", *DIALECTS)}
    assert len(rows) == one["items"] == sum(counts.values())
    assert all(r["language"] == r["family_set"] and set(r) == {"family", "instruction", "reference", "language", "family_set"} for r in rows)
    assert {n: sum(r["family_set"] == n for r in rows) for n in counts} == counts
    assert len({r["family"] for r in rows}) == one["families"]
    forms = [r["language"] + multi.near_form(generate.program_of(r, r["language"]), multi.language(r["language"]).comments) for r in rows]
    assert len(set(forms)) == len(rows)  # no exact or layout-only duplicate within a language (one program may appear in two dialects: their interpreters differ)
    assert one["language"] == MULTI_LANGUAGE and one["seed"] is None and one["sealed"] is True


@needs_python
def test_the_provenance_records_the_template_digest_the_interpreter_pin_and_the_limits(tmp_path: Path, stub: str) -> None:
    provenance = _draw(tmp_path, stub)
    for name in ("python3", *DIALECTS):
        lang = multi.language(name)
        generator = provenance["generator"]["languages"][name]
        assert generator == {"version": multi.GENERATOR_VERSION, "family_set": name, "templates": len(lang.templates),
                             "templates_sha256": hashlib.sha256(b"".join(p.read_bytes() for p in lang.sources)).hexdigest()}
        own = json.loads((tmp_path / f"m-{name}.provenance.json").read_text())
        assert own["generator"] == generator and own["language"] == name and own["interpreter"] == provenance["interpreter"][name]
    python_pin = provenance["interpreter"]["python3"]
    assert python_pin["sha256"] == generate.sha256_file(PYTHON.resolve()) and python_pin["banner"].startswith("Python 3.")
    assert provenance["interpreter"]["lua51-dialect-a"] == {"banner": "Lua 5.1.5 stub", "sha256": generate.sha256_file(Path(stub))}
    assert {"memory_bytes", "cpu_seconds", "wall_seconds", "network"} <= set(provenance["limits"])
    assert len({provenance["generator"]["languages"][n]["templates_sha256"] for n in ("python3", *DIALECTS)}) == 2  # the dialects share their sources


@needs_python
def test_each_language_has_its_own_exam_of_the_same_items_and_every_collection_loads(tmp_path: Path, stub: str) -> None:
    _draw(tmp_path, stub)
    combined = [json.loads(line) for line in (tmp_path / "m.jsonl").read_text().splitlines()]
    for name in ("python3", *DIALECTS):
        own = generate.load_exam(tmp_path / f"m-{name}.jsonl")  # the schema `predict generate` admits
        assert own == [{k: v for k, v in r.items() if k != "language"} for r in combined if r["language"] == name]
        collection = load_collection(tmp_path / f"predict-m-{name}", HERE.parents[1])
        assert collection.language == name and {i["family_set"] for i in collection.items} == {name}
        assert generate.load_provenance(tmp_path / f"m-{name}.jsonl")["language"] == name
    whole = load_collection(tmp_path / "predict-m", HERE.parents[1])
    assert whole.language == MULTI_LANGUAGE and {i["family_set"] for i in whole.items} == {"python3", *DIALECTS}
    assert isinstance(whole.comment_pattern, dict) and whole.comment_pattern["python3"] == "#[^\\n]*"


@needs_python
def test_an_exam_collection_of_a_mixed_exam_reads_each_items_comments_by_its_own_language(tmp_path: Path, stub: str) -> None:
    from materials.examination import overlap

    _draw(tmp_path, stub, per_family=1)
    whole = load_collection(tmp_path / "predict-m", HERE.parents[1])
    py = next(i for i in whole.items if i["language"] == "python3")
    lua = next(i for i in whole.items if i["language"] == "lua51-dialect-a")
    material = tmp_path / "material.jsonl"
    with_comments = [
        {"program": "# a comment\n" + generate.program_of(py, "python3") + "\n# trailing"},
        {"program": "-- a comment\n" + generate.program_of(lua, "lua51-dialect-a") + "\n--[[ trailing ]]"},
    ]
    material.write_text("".join(json.dumps(r) + "\n" for r in with_comments))
    found = overlap.matching_ids([material], whole.items, whole.comment_pattern)
    assert found == {py["id"], lua["id"]}
    assert overlap.audit(material, whole.items, whole.comment_pattern)["near_duplicates"] == 2
    assert overlap.matching_ids([material], whole.items, None) == set()  # without the languages' patterns the comments hide the match


@needs_python
def test_the_seed_stays_in_its_private_file_and_the_command_line_draws_every_language(tmp_path: Path, stub: str, capsys) -> None:
    private = tmp_path / "private"
    private.mkdir(mode=0o700)
    seed_file = private / "seed"
    assert exam.main(["--language", "python3", "--language", f"lua51-dialect-b={stub}", "--seed-file", str(seed_file), "--out",
                      str(private / "out"), "--name", "c", "--per-family", "1"]) == 0
    assert stat.S_IMODE(seed_file.stat().st_mode) == 0o600
    seed = seed_file.read_text().strip()
    assert "python3" in capsys.readouterr().out
    for path in (private / "out").rglob("*"):
        if path.is_file():
            assert seed not in path.read_text()
    assert not (private / "out" / "c-lua51-dialect-a.jsonl").exists()


@needs_python
def test_an_interpreter_that_is_not_the_expected_binary_is_refused(tmp_path: Path, stub: str) -> None:
    with pytest.raises(SystemExit, match="expected"):
        multi.pin(multi.language("lua51-dialect-a"), stub, expect_sha256="0" * 64)
    assert multi.pin(multi.language("lua51-dialect-a"), stub, generate.sha256_file(Path(stub)))["banner"] == "Lua 5.1.5 stub"
    with pytest.raises(SystemExit, match="not a file"):
        multi.pin(multi.language("lua51-dialect-a"), str(tmp_path / "missing"))
    with pytest.raises(SystemExit, match="unknown language"):
        multi.language("cobol")
    with pytest.raises(SystemExit, match="given twice"):
        multi.parse_languages(["python3", "python3"])
    with pytest.raises(SystemExit, match="no interpreter given"):
        multi.language("lua51-dialect-nonesuch").default_interpreter()


def test_the_command_line_refuses_to_mix_the_lua_exam_options_with_languages(tmp_path: Path) -> None:
    base = ["--seed-file", str(tmp_path / "s"), "--out", str(tmp_path / "o"), "--name", "x"]
    with pytest.raises(SystemExit):
        exam.main(["--language", "python3", "--interpreter", "lua", *base])
    with pytest.raises(SystemExit):
        exam.main(["--language", "python3", "--families", "v2", *base])
    with pytest.raises(SystemExit):
        exam.main(base)  # the Lua exam needs its interpreter


@needs_lua
def test_the_lua_exams_are_byte_for_byte_what_they_were_before_the_languages(tmp_path: Path) -> None:
    assert exam.generate_exam(str(LUA), TEST_SEED, tmp_path / "v1", "t", per_family=3)["exam_sha256"] == V1_EXAM_SHA256
    assert exam.generate_exam(str(LUA), TEST_SEED, tmp_path / "v2", "t", per_family=3, families="v2")["exam_sha256"] == V2_EXAM_SHA256
    assert len(programs.TEMPLATES) == 78  # the frozen sets are untouched


@needs_lua
@needs_python
def test_a_four_language_exam_draws_stock_lua_v2_beside_python_and_both_dialects(tmp_path: Path, stub: str) -> None:
    chosen = multi.parse_languages(["lua51=" + str(LUA), "python3", f"lua51-dialect-a={stub}", f"lua51-dialect-b={stub}"])
    provenance = multi.generate_multi(chosen, TEST_SEED, tmp_path, "q", per_family=1)
    rows = [json.loads(line) for line in (tmp_path / "q.jsonl").read_text().splitlines()]
    lua = [r for r in rows if r["language"] == "lua51"]
    assert {r["family_set"] for r in rows} == {"lua51", "python3", *DIALECTS} and len(lua) == 78 + len(programs_v2.TEMPLATES)
    assert {r["template_set"] for r in lua} == {"v1", "v2"} and all("template_set" not in r for r in rows if r["language"] != "lua51")
    assert provenance["interpreter"]["lua51"]["sha256"] == exam.PINNED["sha256"]
    v2 = exam.generate_exam(str(LUA), TEST_SEED, tmp_path / "v2", "t", per_family=1, families="v2")  # the same programs and references as a v2 exam
    assert [(r["family"], r["instruction"], r["reference"]) for r in lua] == [
        (i["family"], i["instruction"], i["reference"]) for i in generate.load_exam(tmp_path / "v2" / "t.jsonl")] and v2["items"] == len(lua)
    assert generate.load_exam(tmp_path / "q-lua51.jsonl") and load_collection(tmp_path / "predict-q", HERE.parents[1]).language == MULTI_LANGUAGE


@needs_lua
def test_the_stock_interpreter_for_lua51_must_be_the_pinned_binary(tmp_path: Path, stub: str) -> None:
    with pytest.raises(SystemExit, match="not the pinned"):
        multi.pin(multi.language("lua51"), stub)


@needs_lua
@needs_python
def test_the_command_line_draws_four_languages(tmp_path: Path, stub: str, capsys) -> None:
    private = tmp_path / "private"
    private.mkdir(mode=0o700)
    assert exam.main(["--language", f"lua51={LUA}", "--language", "python3", "--language", f"lua51-dialect-a={stub}", "--language",
                      f"lua51-dialect-b={stub}", "--seed-file", str(private / "seed"), "--out", str(private / "o"), "--name", "f",
                      "--per-family", "1"]) == 0
    assert "lua51" in capsys.readouterr().out


@needs_lua
@needs_python
def test_a_semantic_exam_keeps_no_memorised_reference_and_records_what_it_dropped(tmp_path: Path, stub: str) -> None:
    from predict import semantic

    chosen = multi.parse_languages(["lua51=" + str(LUA), "python3", f"lua51-dialect-a={stub}"])
    plain = multi.generate_multi(chosen, TEST_SEED, tmp_path / "p", "p", per_family=2)
    sem = multi.generate_multi(chosen, TEST_SEED, tmp_path / "s", "s", per_family=2, semantic_only=True)
    rows = [json.loads(line) for line in (tmp_path / "s" / "s.jsonl").read_text().splitlines()]
    assert rows and all(semantic.why(r["reference"]) is None for r in rows)
    assert sem["semantic"]["thresholds"] == semantic.THRESHOLDS and "semantic" not in plain
    families = {(r["family_set"], r["family"]) for r in rows}
    assert not any(f"{lang}:{fam}" in sem["semantic"]["families_dropped"] for lang, fam in families)
    plain_rows = [json.loads(line) for line in (tmp_path / "p" / "p.jsonl").read_text().splitlines()]
    assert any(semantic.why(r["reference"]) for r in plain_rows)  # the plain exam does hold memorised references
