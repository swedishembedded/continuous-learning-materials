# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
"""What the repository promises about itself: it stands alone (it names no private project), every license header says
GPL-3.0-only, and everything a recipe or an operator names is in it."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
THIS = Path(__file__).resolve()


def tracked() -> list[Path]:
    """The files of the repository: those git tracks, or, before the first commit, those it would add."""
    listed = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"], cwd=ROOT, capture_output=True, check=True)
    return [ROOT / name for name in listed.stdout.decode().split("\0") if name and (ROOT / name).is_file()]


def text_of(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return None


# What may not appear anywhere in the repository, in any case: the name of the private project these materials were taken from,
# in every spelling it had (package, distribution, hyphenated). This file spells it out of pieces, so the check holds for it too.
FORBIDDEN = "b" + "ench"
# Hostnames, paths and notes of the environment the experiments ran in.
INTERNAL = [
    (re.compile(r"/scratch\b|/home/\w|~/project|/Users/\w"), "a path of a machine"),
    (re.compile(r"\bknowledge\s+\d{2,3}\b", re.I), "a reference to an internal knowledge base"),
    (re.compile(r"\bn5\d\d\b|\bgw\b"), "a node name"),
    (re.compile(r"\b20\d\d-\d\d-\d\d\b|\b\d\d:\d\d:\d\d\b"), "a date or a clock time"),
    (re.compile(r"(api[_-]?key|secret|token|password)\s*[:=]\s*[\"'](?!env:)[^\"']{8,}", re.I), "a credential"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "key material"),
]
# The dates the files legitimately hold: the Debian archive snapshot the task image installs from, and the protocol versions of the MCP specification.
ALLOWED_DATE_FILES = {"environments/vim/Dockerfile", "environments/vim/vim_mcp.py", "environments/vim/tests/test_vim_mcp.py"}


def test_the_name_of_the_private_project_appears_nowhere() -> None:
    """In no file's text or path, whatever the case, as a whole word or inside another (the package, the distribution, the hyphenated name)."""
    offences = []
    for path in tracked():
        relative = path.relative_to(ROOT).as_posix()
        if FORBIDDEN in relative.lower():
            offences.append(f"{relative}: in its path")
        text = text_of(path)
        for number, line in enumerate((text or "").splitlines(), start=1):
            if FORBIDDEN in line.lower():
                offences.append(f"{relative}:{number}: {line.strip()[:100]}")
    assert not offences, "\n".join(offences)


def test_the_test_that_forbids_the_name_can_fail() -> None:
    """The check is not vacuous: it finds the name in a path-like string in every spelling the project had."""
    for spelling in ("sven_" + FORBIDDEN, FORBIDDEN + "lib", "sven-" + FORBIDDEN, FORBIDDEN.upper(), "a " + FORBIDDEN.capitalize() + " is"):
        assert FORBIDDEN in spelling.lower()


def test_no_file_carries_an_internal_path_node_note_date_or_credential() -> None:
    offences = []
    for path in tracked():
        relative = path.relative_to(ROOT).as_posix()
        if path == THIS or relative in {"uv.lock", "LICENSE"} or "/fixtures/" in relative:
            continue
        for number, line in enumerate((text_of(path) or "").splitlines(), start=1):
            for pattern, what in INTERNAL:
                if pattern.search(line) and not (what == "a date or a clock time" and relative in ALLOWED_DATE_FILES):
                    offences.append(f"{relative}:{number}: {what}: {line.strip()[:100]}")
    assert not offences, "\n".join(offences)


def test_every_source_file_is_gpl_3_only_with_its_copyright() -> None:
    """Files that can hold a comment say so in their first lines; the others (JSON, the license) are covered by REUSE.toml."""
    suffixes = {".py", ".yaml", ".yml", ".toml", ".sh", ".md", ".lua"}
    missing = []
    for path in tracked():
        relative = path.relative_to(ROOT).as_posix()
        if path.suffix not in suffixes and path.name not in {"Makefile", "Dockerfile", "run-operator"}:
            continue
        if relative in {"uv.lock", "LICENSE"} or "/fixtures/" in relative or path.name == "narrate-before-each-call.md":
            continue
        head = "\n".join((text_of(path) or "").splitlines()[:12])
        if "SPDX-License-Identifier: GPL-3.0-only" not in head or "Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>" not in head:
            missing.append(relative)
    assert not missing, missing


def test_the_license_is_the_gpl_3_text() -> None:
    text = (ROOT / "LICENSE").read_text()
    assert "GNU GENERAL PUBLIC LICENSE" in text and "Version 3, 29 June 2007" in text and "END OF TERMS AND CONDITIONS" in text


# -- what the recipes and the operators name ---------------------------------------------------------------------------

RECIPES = sorted((ROOT / "recipes").rglob("*.yaml"))
STUDIES = sorted((ROOT / "studies").glob("*.yaml"))
OPERATORS = sorted((ROOT / "operators").glob("*.yaml"))
# Inputs a run reads from outside the repository (README, "Where the inputs come from"): not in it, by design.
EXTERNAL_INPUTS = {"data/vim-manual"}
PATH_KEYS = ("instruction", "output_schema", "environment", "system_prompt", "plan", "exam_plan", "unseen_plan", "recipe", "authoring", "propose")


def walk(node):
    if isinstance(node, dict):
        for key, value in node.items():
            yield key, value
            yield from walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from walk(value)


def named_path(value) -> bool:
    """A value a path key holds that names a file of the repository: not a parameter, a standard workflow or nothing."""
    return isinstance(value, str) and not value.startswith(("$params.", "std:"))


def test_there_are_recipes_studies_and_operators_to_check() -> None:
    assert len(RECIPES) == 6 and len(STUDIES) == 2 and len(OPERATORS) == 9


@pytest.mark.parametrize("recipe", RECIPES, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_every_file_a_recipe_names_is_in_the_repository(recipe: Path) -> None:
    document = yaml.safe_load(recipe.read_text())
    assert document["schema"] == "splinter.recipe/v2", recipe
    missing = []
    for key, value in walk(document):
        values = value if isinstance(value, list) else [value]
        if key in PATH_KEYS or key == "files":
            missing += [v for v in values if named_path(v) and not (ROOT / v).is_file()]
    for name, declared in document.get("inputs", {}).items():
        # A workflow's input has no path: its caller binds it.
        path = declared.get("path")
        if path is not None and path not in EXTERNAL_INPUTS and not (ROOT / path).exists():
            missing.append(path)
    uses = {stage["uses"] for stage in document["stages"]}
    missing += [f"operators/{u}.yaml" for u in uses if "." in u and u.split(".")[0] in {"vim"} and not (ROOT / "operators" / f"{u}.yaml").is_file()]
    assert not missing, missing


@pytest.mark.parametrize("recipe", RECIPES, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_a_recipe_binds_every_operator_port_by_name_and_only_those(recipe: Path) -> None:
    stages = yaml.safe_load(recipe.read_text())["stages"]
    kinds = {s["id"]: s["uses"] for s in stages}
    for stage in stages:
        operator = ROOT / "operators" / f"{stage['uses']}.yaml"
        if not operator.is_file():
            continue
        ports = {p["name"]: p for p in yaml.safe_load(operator.read_text())["inputs"]}
        bound = stage.get("inputs", {})
        # A port is one product and required unless its operator file says otherwise.
        assert set(bound) <= set(ports) and {n for n, p in ports.items() if not p.get("optional", False)} <= set(bound), stage["id"]
        for name, value in bound.items():
            values = value if isinstance(value, list) else [value]
            assert ports[name].get("many", False) == isinstance(value, list), (stage["id"], name)
            for v in values:
                producer = kinds.get(v.split(".")[1]) if v.startswith("$stages.") else None
                if producer == "attempt.collect":
                    assert ports[name]["kind"] == "attempts", (stage["id"], name)


@pytest.mark.parametrize("operator", OPERATORS, ids=lambda p: p.name)
def test_an_operator_is_made_of_files_that_are_in_the_repository_and_runs_a_module_that_exists(operator: Path) -> None:
    document = yaml.safe_load(operator.read_text())
    assert document["schema"] == "splinter.operator/v1" and operator.name == document["name"] + ".yaml"
    assert not [c for c in document["code"] if not (ROOT / c).exists()], document["code"]
    program, module = document["command"][0], document["command"][1]
    assert program == "./bin/run-operator" and program.removeprefix("./") in document["code"]
    assert (ROOT / "materials" / "operators" / f"{module}.py").is_file()
    # An operator is made of the shared helpers and the environment it serves.
    assert "materials" in document["code"] and any(c.startswith("environments/") for c in document["code"])


def test_every_repository_operator_is_used_and_found() -> None:
    """Each operator is used by a recipe's stage or named as a protected plan's examiner, and each one used is here."""
    names = {yaml.safe_load(o.read_text())["name"] for o in OPERATORS}
    used = {stage["uses"] for r in RECIPES for stage in yaml.safe_load(r.read_text())["stages"] if stage["uses"].split(".")[0] in {"vim", "predict"}}
    examiners = {(yaml.safe_load(p.read_text()).get("authority") or {}).get("operator") for p in sorted((ROOT / "eval").glob("*.yaml"))}
    used |= examiners - {None}
    assert used == names, (used ^ names)


@pytest.mark.parametrize("study", STUDIES, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_a_study_sets_only_parameters_its_recipe_declares(study: Path) -> None:
    document = yaml.safe_load(study.read_text())
    assert document["schema"] == "splinter.study/v1", study
    recipe = yaml.safe_load((ROOT / document["recipe"]).read_text())
    declared = set(recipe.get("params", {}))
    values = [v or {} for axis in document["matrix"].values() for v in axis.values()] + list(document.get("cells", {}).values())
    unknown = {name for v in values for name in v} - declared
    assert not unknown, unknown
    missing = [p for v in values for k, p in v.items() if k in PATH_KEYS and named_path(p) and not (ROOT / p).is_file()]
    assert not missing, missing


@pytest.mark.parametrize("recipe", RECIPES + STUDIES, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_a_recipe_is_in_block_style(recipe: Path) -> None:
    """No single-line ``{...}`` or ``[...]`` collection: a recipe diffs and is read line by line."""
    flow = [n for n, line in enumerate(recipe.read_text().splitlines(), start=1) if not line.lstrip().startswith("#") and re.search(r"[:\-]\s*[\[{]", line)]
    assert not flow, flow
