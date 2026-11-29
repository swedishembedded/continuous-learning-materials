# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
"""The operators as Splinter runs them: ``./bin/run-operator MODULE --mode MODE --request FILE`` with nothing but a request, in an
environment of its own (no virtualenv, no import path), writing their product under the request's ``out``. An operator that
rejects its input exits 3 and says why on its last line."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SDK = os.environ.get("SPLINTER_OPERATOR_SDK")
pytestmark = pytest.mark.skipif(SDK is None, reason="needs the operator SDK: splinter operator-sdk on PATH, or SPLINTER_OPERATOR_SDK=DIR")
REQUEST_SCHEMA = "splinter.operator-request/1"


def run(operator: str, tmp_path: Path, inputs: dict, parameters: dict | None = None) -> subprocess.CompletedProcess:
    """Run the operator ``operators/NAME.yaml`` as Splinter would: its ``command``, then ``--request`` with the request file."""
    command = yaml.safe_load((ROOT / "operators" / f"{operator}.yaml").read_text())["command"]
    out = tmp_path / "out"
    out.mkdir(exist_ok=True)
    request = tmp_path / "request.json"
    request.write_text(json.dumps({"schema": REQUEST_SCHEMA, "operator": operator, "params": parameters or {}, "inputs": inputs,
                                   "out": str(out), "repository": str(ROOT)}))
    program = str(ROOT / command[0].removeprefix("./"))
    return subprocess.run([program, *command[1:], "--request", str(request)], cwd=out, capture_output=True, text=True, check=False,
                          env={"PATH": os.environ["PATH"], "HOME": str(tmp_path), "TMPDIR": str(tmp_path), "PYTHONPATH": SDK or ""})


def agent_product(root: Path, answers: dict[str, dict]) -> Path:
    """What an ``agent`` stage over the items of a fan-out leaves: ``items.json`` and, per item, its ``output.json``."""
    for name, answer in answers.items():
        (root / name).mkdir(parents=True)
        (root / name / "output.json").write_text(json.dumps(answer))
    (root / "items.json").write_text(json.dumps({"schema": "splinter.items/1", "rejected": [],
                                                 "items": [{"id": i, "path": i} for i in sorted(answers)]}))
    return root


PROPOSAL = {"tasks": [
    {"title": "Tidy the list", "instruction": "Remove the trailing spaces from every line of list.txt and make sure nothing else changes in it.",
     "files": {"list.txt": "apples  \nbananas \ncherries\n"}, "commands": ["edit list.txt", "%s/\\s\\+$//e"], "ideas": ["substitute"]},
    {"title": "Two steps", "context": "A small configuration needs two edits.", "files": {"a.cfg": "port=80\nhost=x\n"},
     "steps": [{"requirement": "Change the port to 8080.", "commands": ["edit a.cfg", "%s/port=80/port=8080/"]},
               {"requirement": "Rename the host to example.", "commands": ["%s/host=x/host=example/"]}], "ideas": ["steps"]},
    {"title": "Does nothing", "instruction": "Make a change to the list that leaves every line exactly as it is already.",
     "files": {"list.txt": "apples\n"}, "commands": ["edit list.txt"], "ideas": []},
]}


def test_the_tasks_operator_writes_the_admitted_tasks_as_task_manifests_and_a_report(tmp_path: Path) -> None:
    proposals = agent_product(tmp_path / "proposals", {"s1": PROPOSAL})
    done = run("vim.manual.tasks", tmp_path, {"proposals": [str(proposals)]})
    assert done.returncode == 0, done.stdout + done.stderr
    names = sorted(p.stem for p in (tmp_path / "out" / "train").glob("*.yaml"))
    assert len(names) == 2 and all(n.startswith("manual-") for n in names)
    report = json.loads((tmp_path / "out" / "manual-tasks.json").read_text())
    assert (report["candidates"], report["admitted"], report["refused"]) == (3, 2, 1)
    assert report["refusals"][0]["reason"] == "the reference changes nothing"
    task = json.loads((tmp_path / "out" / "train" / f"{names[0]}.yaml").read_text())
    assert task["schema"] == "splinter.task/v1" and task["family"] == "manual"
    assert (ROOT / task["environment"]).is_file()


def test_the_refusals_review_and_fixes_operators_make_the_items_of_a_fan_out(tmp_path: Path) -> None:
    proposals = agent_product(tmp_path / "proposals", {"s1": PROPOSAL})
    for mode, key in (("refusals", "refused"), ("review", "review")):
        work = tmp_path / mode
        work.mkdir()
        done = run(f"vim.manual.{mode}", work, {"proposals": [str(proposals)]})
        assert done.returncode == 0, done.stdout + done.stderr
        items = json.loads((work / "out" / "items.json").read_text())["items"]
        assert items and all((work / "out" / i["path"]).is_dir() for i in items), key


def test_an_operator_that_admits_nothing_rejects_its_input_with_the_reason(tmp_path: Path) -> None:
    proposals = agent_product(tmp_path / "proposals", {"s1": {"tasks": []}})
    done = run("vim.manual.tasks", tmp_path, {"proposals": [str(proposals)]})
    assert done.returncode == 3 and "no task admitted" in done.stdout.splitlines()[-1]


def test_a_request_of_another_schema_is_refused(tmp_path: Path) -> None:
    request = tmp_path / "request.json"
    request.write_text(json.dumps({"schema": "something.else/1"}))
    done = subprocess.run([str(ROOT / "bin" / "run-operator"), "vim_manual", "--mode", "tasks", "--request", str(request)],
                          capture_output=True, text=True, check=False, env={"PATH": os.environ["PATH"], "PYTHONPATH": SDK or ""})
    assert done.returncode == 2 and REQUEST_SCHEMA in done.stderr


@pytest.mark.skipif(shutil.which("lua5.1") is None, reason="needs a Lua 5.1 interpreter (lua5.1) to derive the outputs")
def test_the_prediction_operator_writes_self_contained_tasks_and_excludes_what_it_is_told(tmp_path: Path) -> None:
    first = tmp_path / "first"
    first.mkdir()
    done = run("predict.tasks", first, {}, {"seed": 1, "limit": 4})
    assert done.returncode == 0, done.stdout + done.stderr
    tasks = sorted((first / "out" / "train").glob("*.yaml"))
    assert len(tasks) == 4
    task = json.loads(tasks[0].read_text())
    assert "program.lua" in task["initial"]["files"] and "expected" not in task
    assert set(task["verify"]["command"]["files"]) == {"check.sh", "reference.txt"}
    # The same draw with the first one's programs excluded holds none of them.
    second = tmp_path / "second"
    second.mkdir()
    done = run("predict.tasks", second, {"exclude": [str(first / "out")]}, {"seed": 1, "limit": 4, "split": "eval"})
    assert done.returncode == 0, done.stdout + done.stderr
    programs = {json.loads(t.read_text())["initial"]["files"]["program.lua"] for t in tasks}
    again = {json.loads(t.read_text())["initial"]["files"]["program.lua"] for t in (second / "out" / "eval").glob("*.yaml")}
    assert again and not programs & again
