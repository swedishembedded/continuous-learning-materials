# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Swedish Embedded AB implements solutions for publishing reproducible agent task sets that run
# without the tooling that built them for its clients. If your team needs expertise in
# executable agent tasks and Harbor datasets then you can procure our services by sending an email to
# info@swedishembedded.com.
"""Admitted vim tasks written as standalone Harbor tasks.

An admitted task (``manual_tasks.Admitted``) becomes one directory ``<out>/train/<name>`` that ``harbor run -p`` and
splinter's ``tasks.pin`` read with nothing else installed:

* ``environment/``: the files ``environment.toml`` lists (the Dockerfile and what it copies) and ``workspace/``, the
  task's starting files;
* ``task.toml``: the task's metadata, the agent and verifier limits and the environment's MCP server declaration. The
  verifier runs in the agent's sandbox once the agent is done (Harbor's default), so the workspace is the agent's own;
* ``instruction.md``, ``solution/solve.sh`` (the reference) and ``tests/``: the expected files and the hidden verifier
  ``test.sh``, with its grading library (``materials/grading``) shipped in ``tests/materials/``.

Every generated task is practice: it is written under ``train/``, never ``eval/``. Writing the same tasks again gives the
same bytes.
"""

from __future__ import annotations

import json
import shutil
import tomllib
from pathlib import Path

from environments.vim import manual_tasks as manual

SIDE = "train"
ENVIRONMENT_FILE = "environment.toml"
GRADING = Path(__file__).resolve().parents[2] / "materials" / "grading"
SHIPPED = ("verify.sh", "grade.py")

# The hidden verifier of every task: the files the agent left must be the expected files, byte for byte.
TEST_SH = """#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
# Hidden verifier: the files the agent left must be exactly tests/expected/, byte for byte, and nothing else.
set -uo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/materials/verify.sh"

cd "${materials_repo}" || materials_fail "no workspace"
differences="$(diff -rq --no-dereference --exclude=.git "$(dirname "${BASH_SOURCE[0]}")/expected" . 2>&1)" \\
    || materials_fail "the files differ from the expected result: ${differences//$'\\n'/; }"
materials_pass
"""


def _toml_list(values: list[str]) -> str:
    return "[ " + ", ".join(json.dumps(v) for v in values) + ",]" if values else "[]"


def environment_spec(environment: Path) -> tuple[list[Path], list[dict]]:
    """The image's files and the MCP servers every task of the environment declares (``environment.toml``)."""
    spec = tomllib.loads((environment / ENVIRONMENT_FILE).read_text())
    files = spec.get("files")
    if not isinstance(files, list) or "Dockerfile" not in files:
        raise ValueError(f"{environment / ENVIRONMENT_FILE}: files must list the image's Dockerfile and what it copies")
    paths = [environment / name for name in files]
    for name, path in zip(files, paths, strict=True):
        if Path(name).is_absolute() or ".." in Path(name).parts or Path(name).parts[0] == "workspace" or not path.is_file():
            raise ValueError(f"{environment / ENVIRONMENT_FILE}: {name!r} is not a file of the environment")
    return paths, spec.get("environment", {}).get("mcp_servers", [])


def task_toml(a: manual.Admitted, servers: list[dict]) -> str:
    """The task's ``task.toml``: its metadata (``family`` is the unit a split and a report cluster by), the limits and the tool servers."""
    c = a.candidate
    lines = [
        'schema_version = "1.4"', "artifacts = []", "",
        "[task]", f'name = "swedishembedded/vim-{a.name}"', f"description = {json.dumps(c.title)}", "authors = []", "keywords = []", "",
        "[metadata]", 'suite = "vim"', f'dimension = "vim.{a.name}"', f'category = "{a.kind}"', f"difficulty = {manual.tier(a.steps)}",
        f"steps = {a.steps}", f'family = "{a.kind}"', 'environment = "vim"', f"ideas = {_toml_list(list(c.ideas))}",
        f"source = {json.dumps(c.source)}",
        # Where a relabelled task came from (source task, attempt, policy model); tasks made any other way carry none.
        *(["provenance = { " + ", ".join(f"{k} = {json.dumps(v)}" for k, v in sorted(a.origin["provenance"].items())) + " }"]
          if "provenance" in a.origin else []),
        "", "[verifier]", "timeout_sec = 60.0", "collect = []", "",
        "[verifier.env]", 'MATERIALS_SCORING = "all"', "",
        "[agent]", "timeout_sec = 600.0", "",
        "[environment]", 'network_mode = "public"', "build_timeout_sec = 600.0", 'os = "linux"',
    ]
    for server in servers:
        lines += ["[[environment.mcp_servers]]", f'name = {json.dumps(server["name"])}', f'transport = {json.dumps(server["transport"])}',
                  f'command = {json.dumps(server["command"])}', f"args = {_toml_list(server.get('args', []))}"]
    lines += ["", "[environment.env]", "", "[solution.env]", ""]
    return "\n".join(lines)


def instruction(a: manual.Admitted) -> str:
    files = "\n\n".join(f"`{n}`\n\n```text\n{t.rstrip(chr(10))}\n```" for n, t in a.candidate.files.items())
    return a.candidate.instruction + "\n\n## Starting point\n\n" + files + "\n"


def write_tasks(admitted: list[manual.Admitted], out: Path, environment: Path) -> list[str]:
    """Write every task into ``out/train/<name>`` (replacing one of the same name) from the environment's directory; return the names."""
    files, servers = environment_spec(environment)
    for a in admitted:
        task = out / SIDE / a.name
        shutil.rmtree(task, ignore_errors=True)
        for sub in ("environment/workspace", "tests/expected", "tests/materials", "solution"):
            (task / sub).mkdir(parents=True, exist_ok=True)
        for source in files:
            shutil.copyfile(source, task / "environment" / source.relative_to(environment))
        for name, text in a.candidate.files.items():
            manual.write_file(task / "environment" / "workspace" / name, text)
        for name, text in a.expected.items():
            manual.write_file(task / "tests" / "expected" / name, text)
        for name in SHIPPED:
            shutil.copyfile(GRADING / name, task / "tests" / "materials" / name)
        (task / "task.toml").write_text(task_toml(a, servers))
        (task / "instruction.md").write_text(instruction(a), encoding="utf-8")
        (task / "tests" / "test.sh").write_text(TEST_SH)
        (task / "solution" / "solve.sh").write_text(manual.solve_sh(a.reference, replayed=bool(a.calls)), encoding="utf-8")
        (task / "tests" / "test.sh").chmod(0o755)
        (task / "solution" / "solve.sh").chmod(0o755)
    return [a.name for a in admitted]
