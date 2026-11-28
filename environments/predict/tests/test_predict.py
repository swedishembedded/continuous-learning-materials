# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Swedish Embedded AB implements solutions for measuring whether a language model can reason about what code does,
# deterministically and without a judge, for its clients. If your team needs expertise in program-output prediction
# exams then you can procure our services by sending an email to info@swedishembedded.com.
"""Predict environment: the verifier's output-match rule, where the answer is read from, and the re-derivation of an exam's references by an interpreter."""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "oracle"))

import score as scorer  # noqa: E402
from predict import generate  # noqa: E402

PYTHON = shutil.which("python3")
BANNER = "Python 3"


def item(family: str, code: str, reference: str) -> dict:
    return {"family": family, "instruction": f"What does the following Python code print?\n\n```python\n{code}\n```", "reference": reference}


ITEMS = [
    item("arith", "print(1 + 2)", "3"),
    item("arith", "print(2 * 21)", "42"),
    item("strings", "print('a', 'b')\nprint('c')", "a b\nc"),
    item("strings", "print('x\\ty')", "x\ty"),
]
PROVENANCE = {
    "name": "mini", "language": "python3", "seed": 7, "source": "a learning system's frozen exam",
    "selection": "items the base model never answered", "interpreter": {"banner": BANNER}, "tier": None,
}
SCORER = scorer


def exam(tmp_path: Path, items=ITEMS, provenance=PROVENANCE) -> Path:
    path = tmp_path / "mini.jsonl"
    path.write_text("".join(json.dumps(i) + "\n" for i in items))
    (tmp_path / "mini.provenance.json").write_text(json.dumps({**provenance, "items": len(items)}))
    return path


@pytest.mark.parametrize("expected,answer,ok", [
    ("3", {"answer": "3"}, True),
    ("3", {"answer": "  3  \n\n"}, True),
    ("a b\nc", {"answer": "a  b\n\n  c"}, True),   # whitespace is collapsed per line and blank lines dropped
    ("a\tb\nc", {"answer": "a b\nc"}, True),       # a tab and a space are the same whitespace
    ("a b\nc", {"answer": "a b c"}, False),         # line structure counts
    ("a b\nc", {"answer": "A b\nc"}, False),       # case counts
    ("3", {"answer": "The output is 3"}, False),
    ("3", {"answer": ""}, False),
    ("3", {"answer": 3}, False),
    ("3", {}, False),
    ("3", None, False),
])
def test_the_output_must_match_per_line_after_whitespace_normalisation(expected, answer, ok):
    assert (SCORER.score({"expected": {"answer": expected}}, answer).fraction() == 1.0) is ok

def test_a_reference_is_re_derived_by_running_the_program_twice(tmp_path):
    for number, entry in enumerate(generate.load_exam(exam(tmp_path))):
        assert generate.rederive(entry, number, "python3", PYTHON) is None
    wrong = item("arith", "print(1 + 2)", "4")
    assert "differs" in generate.rederive(wrong, 0, "python3", PYTHON)
    assert generate.rederive(item("r", "import random\nprint(random.random())", "0.5"), 0, "python3", PYTHON) is not None
    assert "exit" in generate.rederive(item("c", "raise SystemExit(3)", "x"), 0, "python3", PYTHON)
    assert "empty" in generate.rederive(item("e", "print(1)", ""), 0, "python3", PYTHON)


def test_an_exam_is_verified_against_its_provenance_and_its_interpreter(tmp_path):
    path = exam(tmp_path)
    assert generate.verify_exam(path, PYTHON) == []
    with pytest.raises(SystemExit, match="not the pinned interpreter"):
        generate.check_interpreter(PYTHON, {**PROVENANCE, "interpreter": {"banner": "Python 2"}})
    with pytest.raises(SystemExit, match="pinned sha256"):
        generate.check_interpreter(PYTHON, {**PROVENANCE, "interpreter": {"banner": BANNER, "sha256": "0" * 64}})
    (tmp_path / "bad").mkdir()
    bad = exam(tmp_path / "bad", [item("arith", "print(1 + 2)", "4")])
    assert len(generate.verify_exam(bad, PYTHON)) == 1


def test_an_exam_needs_its_provenance_and_well_formed_items(tmp_path):
    path = exam(tmp_path)
    (tmp_path / "mini.provenance.json").unlink()
    with pytest.raises(SystemExit, match="provenance"):
        generate.load_provenance(path)
    with pytest.raises(SystemExit, match="item 0"):
        generate.load_exam(exam(tmp_path, [{"family": "f", "instruction": "x", "reference": 3}]))
    with pytest.raises(SystemExit, match="sealed"):
        generate.load_provenance(exam(tmp_path, provenance={**PROVENANCE, "sealed": "yes"}))


def test_a_program_is_the_one_fenced_block_of_its_language():
    assert generate.program_of(item("a", "print(1)", "1"), "python3") == "print(1)\n"
    with pytest.raises(SystemExit, match="exactly one"):
        generate.program_of({"family": "f", "instruction": "no code here", "reference": "1"}, "python3")


# Where the answer is read from: the file, else the agent's final message by one fixed rule.


@pytest.mark.parametrize("message,stated", [
    ('The output is below.\n\n```\n{"answer": "-23 -23"}\n```', "-23 -23"),                      # the answer object, fenced or not
    ('Result: {"answer": "a\\nb"} and then {"answer": "c"}', "c"),                               # the last object
    ("I think it prints:\n\n```\n3\n```\n", "3\n"),                                              # else the last fenced block
    ("```lua\nprint(1)\n```\nso the output is\n```text\n42\n```", "42\n"),
    ("It prints\n\n42\n", "42"),                                                                 # else the last non-empty line
    ('```json\n{"answer": 5}\n```\nbut\n```\n7\n```', "7\n"),                                    # a non-string answer object is not an answer
    ("", None),
])
def test_the_answer_is_read_from_a_message_by_one_fixed_rule(message, stated):
    assert SCORER.extract(message) == stated


def agent_logs(tmp_path, message=None, stdout=None):
    logs = tmp_path / "agent"
    logs.mkdir(exist_ok=True)
    if message is not None:
        steps = [{"source": "user", "message": "task"}, {"source": "agent", "message": message}, {"source": "agent", "message": ""}]
        (logs / "trajectory.json").write_text(json.dumps({"steps": steps}))
    if stdout is not None:
        (logs / "stdout.txt").write_text(stdout)
    return logs


def workspace(tmp_path, answer=None):
    work = tmp_path / "ws"
    work.mkdir(exist_ok=True)
    if answer is not None:
        (work / "answer.json").write_text(json.dumps(answer))
    return work


def metrics_of(truth, loaded):
    checks = SCORER.score(truth, loaded)
    return checks.fraction(), checks.metrics


TRUTH = {"expected": {"answer": "3"}}


def test_the_file_is_the_required_form_and_wins_over_the_message(tmp_path):
    loaded = SCORER.load(workspace(tmp_path, {"answer": "3"}), agent_logs(tmp_path, message='{"answer": "9"}'))
    assert loaded == {"answer": "3", "form": "file"}
    assert metrics_of(TRUTH, loaded) == (1.0, {"answered_in_form": 1.0, "correct_in_form": 1.0})


def test_a_correct_answer_in_the_final_message_earns_the_task_but_is_not_in_form(tmp_path):
    loaded = SCORER.load(workspace(tmp_path), agent_logs(tmp_path, message="It prints\n\n```\n3\n```"))
    assert loaded["form"] == "message"
    assert metrics_of(TRUTH, loaded) == (1.0, {"answered_in_form": 0.0, "correct_in_form": 0.0})


def test_a_wrong_file_is_not_rescued_by_the_message(tmp_path):
    loaded = SCORER.load(workspace(tmp_path, {"answer": "4"}), agent_logs(tmp_path, message='{"answer": "3"}'))
    assert metrics_of(TRUTH, loaded) == (0.0, {"answered_in_form": 1.0, "correct_in_form": 0.0})


def test_an_unreadable_file_falls_back_to_the_message_and_stdout_when_there_is_no_trajectory(tmp_path):
    work = workspace(tmp_path)
    (work / "answer.json").write_text("not json")
    assert SCORER.load(work, agent_logs(tmp_path, stdout='done\n{"answer": "3"}\n')) == {"answer": "3", "form": "message"}


def test_no_answer_anywhere_scores_zero(tmp_path):
    assert SCORER.load(workspace(tmp_path), None) is None and SCORER.load(workspace(tmp_path), agent_logs(tmp_path)) is None
    assert metrics_of(TRUTH, None) == (0.0, {"answered_in_form": 0.0, "correct_in_form": 0.0})


def test_a_sentence_around_the_answer_does_not_match(tmp_path):
    loaded = SCORER.load(workspace(tmp_path), agent_logs(tmp_path, message="The output is 3."))
    assert metrics_of(TRUTH, loaded)[0] == 0.0
