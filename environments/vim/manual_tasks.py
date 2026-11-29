# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Swedish Embedded AB implements solutions for turning product documentation into verified
# practice tasks for AI agents for its clients. If your team needs expertise in
# document-grounded, executable task generation then you can procure our services by sending
# an email to info@swedishembedded.com.
"""Vim tasks from proposals: a model's idea of an editing task, made real by running Vim.

A proposal is the start files, the Ex commands that edit them and an outcome-only request. The model
never states the expected result: this module runs the commands in the same headless Vim the vim tool
and the reference solutions use, and the files that leave it are the expected files. A proposal is
admitted only when

* its shape is within bounds (file names, sizes, command count, no shell, no files outside the workspace),
* Vim ran it without an error message, in the task image's locale, and left text (UTF-8) files; the expected files are
  the bytes Vim wrote (a file Vim reads as DOS keeps its carriage returns, as the byte-for-byte verifier sees it),
* it changes something (a task the untouched workspace passes is no task) and the result is the same on
  a second run,
* its request does not contain one of its own commands (the answer is not the question), and
* it is new: no earlier admitted task has the same commands or the same start files and request.

Every admitted task is written as a Splinter task manifest (``environments/vim/manifests.py``) and carries its tier: the number of
distinct edit commands the reference needs, which is how a campaign makes the next generation harder.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple

WRAPPER = ("vim", "-Nu", "NONE", "-i", "NONE", "-n", "-es", "-Z")
FAMILY = "manual"
MAX_FILES = 5
MAX_FILE_BYTES = 4096
MAX_COMMANDS = 60
MAX_COMMAND_CHARS = 400
INSTRUCTION_CHARS = (40, 1600)
VIM_TIMEOUT_SEC = 30
# The task image (environments/vim/Dockerfile) sets no locale, so its Vim's 'encoding' is latin1. Vim is run in the same
# locale here, whatever the operator's own: a reference that Vim on the image does not reproduce must not be admitted.
TASK_IMAGE_LOCALE = "C"
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
# A command that leaves Vim's own text editing: a shell, a sourced file, an embedded interpreter.
OUTSIDE = re.compile(r"^\s*(!|r\s*!|w\s*!|so(urce)?\b|runtime\b|cd\b|lcd\b|py(thon)?3?\b|lua\b|perl\b|ruby\b)", re.I)
BOOKKEEPING = re.compile(r"^\s*(args?|e(dit)?|enew|wq?a(ll)?|w(rite)?|up(date)?|qa?(ll)?!?|x(it|all)?|set\s+nomore)\b")
ERROR_LINE = re.compile(r"^E\d+:", re.M)

class Refusal(NamedTuple):
    """A proposal that was not admitted: its title, why, and the proposal as the model wrote it (what a repair is given)."""

    title: str
    reason: str
    proposal: dict


def proposal_of(candidate: "Candidate") -> dict:
    if candidate.ends:
        starts = (0, *candidate.ends[:-1])
        return {"title": candidate.title, "context": candidate.context, "files": candidate.files,
                "steps": [{"requirement": r, "commands": list(candidate.commands[a:b])}
                          for r, a, b in zip(candidate.requirements, starts, candidate.ends)],
                "ideas": list(candidate.ideas)}
    return {"title": candidate.title, "instruction": candidate.instruction, "files": candidate.files,
            "commands": list(candidate.commands), "ideas": list(candidate.ideas)}


class Rejected(Exception):
    """A proposal that is not admitted, with the reason."""


@dataclass(frozen=True)
class Candidate:
    """A proposal that passed its shape checks."""

    source: str
    title: str
    instruction: str
    files: dict[str, str]
    commands: tuple[str, ...]
    ideas: tuple[str, ...]
    # A task written as steps: one requirement each, with the commands that meet it. ``ends`` is how many of ``commands``
    # the first i steps hold; empty for a task written as one request and one reference.
    context: str = ""
    requirements: tuple[str, ...] = ()
    ends: tuple[int, ...] = ()


@dataclass
class Admitted:
    candidate: Candidate
    expected: dict[str, str]
    steps: int
    states: tuple[dict[str, str], ...] = ()  # the files before the first step and after each step, when written as steps
    name: str = ""
    # The task's category and family: ``manual`` for a task whose reference a model wrote, another for a task made
    # outcome first (``environments/vim/backward_tasks.py``).
    kind: str = FAMILY
    # The reference as calls of the vim tool (each its commands, written in full; the tool adds ``qall!``), when it is
    # not the candidate's commands run as one call that ends with ``wqall``.
    calls: tuple[tuple[str, ...], ...] = ()
    # What the task was made from, as a later stage needs it (the outcome-first pipeline's goal and intended changes).
    origin: dict = field(default_factory=dict)

    @property
    def reference(self) -> tuple[tuple[str, ...], ...]:
        """The reference as calls of the vim tool."""
        return self.calls or ((*self.candidate.commands, "wqall"),)


def candidates(proposal: dict, source: str) -> tuple[list[Candidate], list[Refusal]]:
    """The candidates of one proposal object (``{"tasks": [...]}``) and the refusals of those that are malformed."""
    good: list[Candidate] = []
    bad: list[Refusal] = []
    for raw in proposal.get("tasks", []) if isinstance(proposal, dict) else []:
        title = str(raw.get("title", "?")) if isinstance(raw, dict) else "?"
        try:
            good.append(_shape(raw, source))
        except Rejected as why:
            bad.append(Refusal(title, str(why), raw if isinstance(raw, dict) else {}))
    return good, bad


def _shape(raw: object, source: str) -> Candidate:
    if not isinstance(raw, dict):
        raise Rejected("a task is not an object")
    title, instruction = raw.get("title"), raw.get("instruction")
    files, commands, ideas = raw.get("files"), raw.get("commands"), raw.get("ideas", [])
    context, requirements, ends = "", (), ()
    if "steps" in raw:
        instruction, commands, context, requirements, ends = _steps(raw)
    if not isinstance(title, str) or not title.strip():
        raise Rejected("no title")
    if not isinstance(instruction, str) or not INSTRUCTION_CHARS[0] <= len(instruction.strip()) <= INSTRUCTION_CHARS[1]:
        raise Rejected("the request is missing or outside its length bounds")
    if not isinstance(files, dict) or not 1 <= len(files) <= MAX_FILES:
        raise Rejected(f"between 1 and {MAX_FILES} start files are needed")
    for name, text in files.items():
        if not NAME.match(name) or ".." in name:
            raise Rejected(f"file name {name!r} is not a plain name")
        if not isinstance(text, str) or len(text.encode()) > MAX_FILE_BYTES or "\0" in text:
            raise Rejected(f"file {name!r} is not text within {MAX_FILE_BYTES} bytes")
    if not isinstance(commands, list) or not all(isinstance(c, str) for c in commands):
        raise Rejected("commands must be a list of strings")
    commands = _without_trailing_exit(commands)
    if not 1 <= len(commands) <= MAX_COMMANDS:
        raise Rejected(f"between 1 and {MAX_COMMANDS} commands are needed")
    for line in commands:
        if not isinstance(line, str) or not line.strip() or len(line) > MAX_COMMAND_CHARS or "\n" in line:
            raise Rejected("a command is empty, over-long or spans lines")
        if OUTSIDE.match(line):
            raise Rejected(f"command {line!r} leaves Vim's text editing")
    if not isinstance(ideas, list) or not all(isinstance(i, str) for i in ideas):
        raise Rejected("ideas must be a list of strings")
    return Candidate(source, title.strip(), instruction.strip(), dict(files), tuple(commands), tuple(ideas),
                     context, requirements, ends)


REQUIREMENT_CHARS = (8, 500)
CONTEXT_CHARS = (10, 300)
MAX_STEPS = 8


def _steps(raw: dict) -> tuple[str, list[str], str, tuple[str, ...], tuple[int, ...]]:
    """The request, the commands, the context, the requirements and the step ends of a task written as steps. The request
    is the context and the numbered requirements, so the person reads what the reviewer reads."""
    context, steps = raw.get("context"), raw.get("steps")
    if not isinstance(context, str) or not CONTEXT_CHARS[0] <= len(context.strip()) <= CONTEXT_CHARS[1]:
        raise Rejected("the context sentence is missing or outside its length bounds")
    if not isinstance(steps, list) or not 1 <= len(steps) <= MAX_STEPS or not all(isinstance(x, dict) for x in steps):
        raise Rejected(f"between 1 and {MAX_STEPS} steps are needed")
    requirements: list[str] = []
    commands: list[str] = []
    ends: list[int] = []
    for number, step in enumerate(steps, start=1):
        requirement, lines = step.get("requirement"), step.get("commands")
        if not isinstance(requirement, str) or not REQUIREMENT_CHARS[0] <= len(requirement.strip()) <= REQUIREMENT_CHARS[1]:
            raise Rejected(f"step {number}: the requirement is missing or outside its length bounds")
        if not isinstance(lines, list) or not lines or not all(isinstance(c, str) for c in lines):
            raise Rejected(f"step {number}: commands must be a non-empty list of strings")
        requirements.append(requirement.strip())
        commands += lines
        ends.append(len(commands))
    trimmed = _without_trailing_exit(commands)
    if len(trimmed) != len(commands):  # the writing and quitting a model puts at the end belong to no step
        ends[-1] = len(trimmed)
        commands = trimmed
    if len(set(ends)) != len(ends):
        raise Rejected("a step holds only the writing and quitting commands")
    body = requirements[0] if len(requirements) == 1 else "\n".join(f"{i}. {r}" for i, r in enumerate(requirements, start=1))
    return f"{context.strip()}\n\n{body}" if len(requirements) > 1 else f"{context.strip()} {body}", commands, context.strip(), tuple(requirements), tuple(ends)


TRAILING_EXIT = {"wqall", "wqa", "xall", "xa", "qall!", "qa!", "qall", "qa"}


def _without_trailing_exit(commands: list[str]) -> list[str]:
    """The commands without the writing and quitting a model puts at the end: the runner adds its own."""
    out = list(commands)
    while out and out[-1].strip() in TRAILING_EXIT:
        out.pop()
    return out


def run_states(candidate: Candidate, vim: tuple[str, ...] = WRAPPER) -> tuple[dict[str, str], ...]:
    """The files before the first step and after each step, each from a run of the commands up to that step."""
    states = [dict(candidate.files)]
    for number, end in enumerate(candidate.ends, start=1):
        try:
            states.append(run_reference(candidate, vim, upto=end))
        except Rejected as why:
            raise Rejected(f"step {number}: {why}") from None
        if states[-1] == states[-2]:
            raise Rejected(f"step {number} changes nothing")
    return tuple(states)


def run_reference(candidate: Candidate, vim: tuple[str, ...] = WRAPPER, upto: int | None = None) -> dict[str, str]:
    """The files Vim leaves when the candidate's commands (the first ``upto`` of them) run on its start files, as the vim
    tool runs them. Raises :class:`Rejected` when Vim printed an error, timed out or left a file that is not text."""
    with tempfile.TemporaryDirectory(prefix="vim-manual-") as scratch:
        work, aside = Path(scratch, "workspace"), Path(scratch, "aside")
        work.mkdir()
        aside.mkdir()
        for name, text in candidate.files.items():
            write_file(work / name, text)
        messages = aside / "messages"
        script = aside / "script.vim"
        # The messages are collected from the first command on, so a refusal can say which command Vim objected to.
        script.write_text("\n".join([f"redir! > {messages}", *candidate.commands[:upto], "redir END", "wqall", "qall!"]) + "\n",
                          encoding="utf-8")
        try:
            done = subprocess.run([*vim, "-S", str(script)], cwd=work, stdin=subprocess.DEVNULL, capture_output=True,
                                  timeout=VIM_TIMEOUT_SEC,
                                  env={"HOME": scratch, "PATH": "/usr/bin:/bin", "LC_ALL": TASK_IMAGE_LOCALE})
        except subprocess.TimeoutExpired:
            raise Rejected("Vim did not finish") from None
        said = messages.read_text(errors="replace") if messages.exists() else ""
        error = next((line for line in said.splitlines() if ERROR_LINE.match(line)), None)
        if error or done.returncode != 0:
            raise Rejected(f"Vim reported an error: {error}" if error else f"Vim exited {done.returncode}")
        try:
            return read_files(work)
        except UnicodeDecodeError:
            raise Rejected("the reference left a file that is not text") from None


def write_file(path: Path, text: str) -> None:
    """Write ``text`` as exactly its UTF-8 bytes: no newline translation, whatever the platform or locale."""
    path.write_bytes(text.encode("utf-8"))


def read_files(root: Path) -> dict[str, str]:
    """Every file under ``root`` by relative path, as exactly the text of its bytes: a carriage return stays one (text
    mode would turn CR LF into LF and hide what the verifier compares). Raises :class:`UnicodeDecodeError` for a file that
    is not UTF-8."""
    return {path.relative_to(root).as_posix(): path.read_bytes().decode("utf-8")
            for path in sorted(root.rglob("*")) if path.is_file()}


def steps(commands: tuple[str, ...]) -> int:
    """The number of distinct editing commands, bookkeeping (opening, writing, quitting) not counted."""
    return len({" ".join(c.split()) for c in commands if not BOOKKEEPING.match(c)})


def tier(step_count: int) -> int:
    """The difficulty a reference of this many distinct commands has: 1 (a couple) to 6 (twenty or more)."""
    return next(i + 1 for i, bound in enumerate((2, 4, 7, 12, 19, 10**9)) if step_count <= bound)


def admit(batch: list[Candidate], known: set[str] | None = None, vim: tuple[str, ...] = WRAPPER) -> tuple[list[Admitted], list[Refusal]]:
    """The candidates that pass every gate, in a stable order, and the (title, reason) of the others.
    ``known`` holds fingerprints of tasks an earlier generation admitted; the admitted ones are added to it."""
    seen = known if known is not None else set()
    admitted: list[Admitted] = []
    refused: list[Refusal] = []
    for c in sorted(batch, key=lambda c: (c.source, c.title, c.commands)):
        try:
            if any(len(cmd) >= 6 and cmd.strip() in c.instruction for cmd in c.commands if not BOOKKEEPING.match(cmd)):
                raise Rejected("the request contains one of the reference's own commands")
            states = run_states(c, vim) if c.ends else ()
            expected = states[-1] if states else run_reference(c, vim)
            if expected == c.files:
                raise Rejected("the reference changes nothing")
            if run_reference(c, vim) != expected:
                raise Rejected("the reference does not give the same result twice")
            by_commands = fingerprint("commands", [" ".join(x.split()) for x in c.commands])
            by_text = fingerprint("text", [c.instruction, json.dumps(c.files, sort_keys=True)])
            if by_commands in seen or by_text in seen:
                raise Rejected("a task with the same commands or the same request and files exists")
        except Rejected as why:
            refused.append(Refusal(c.title, str(why), proposal_of(c)))
            continue
        seen.update((by_commands, by_text))
        n = steps(c.commands)
        admitted.append(Admitted(c, expected, n, states=states, name=task_name(c)))
    return admitted, refused


def review_items(a: Admitted) -> dict[str, dict]:
    """What a reviewer is shown of an admitted task, by item id: for a task written as steps one item per step (its
    requirement, the files before it and after it: a small difference to check against one sentence), else the request,
    the files before and the files the reference leaves."""
    if not a.states:
        return {a.name: {"request": a.candidate.instruction, "before": a.candidate.files, "after": a.expected}}
    return {f"{a.name}.{i}": {"request": requirement, "before": before, "after": after}
            for i, (requirement, before, after) in enumerate(zip(a.candidate.requirements, a.states, a.states[1:]), start=1)}


def approved(a: Admitted, ok: set[str]) -> bool:
    """Whether every item the reviewer was shown of the task was found consistent."""
    return all(item in ok for item in review_items(a))


def fingerprint(kind: str, parts: list[str]) -> str:
    return hashlib.sha256((kind + "\0" + "\0".join(parts)).encode()).hexdigest()


def task_name(c: Candidate) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", c.title.lower()).strip("-")[:40] or "task"
    digest = hashlib.sha256(json.dumps([c.instruction, c.files, c.commands], sort_keys=True).encode()).hexdigest()[:8]
    return f"manual-{digest}-{slug}"


def solve_sh(calls: tuple[tuple[str, ...], ...], replayed: bool = False) -> str:
    """The reference solution: each call of the vim tool as the tool makes it (its commands, one per line, then ``qall!``,
    sourced by one headless Vim in the workspace). A model's reference is one call that must run without an error; a
    replayed attempt keeps what each of its calls wrote even when Vim reported an error, as the tool does."""
    if not replayed:
        body = "\n".join([*calls[0], "qall!"])
        return ("#!/usr/bin/env bash\n# Reference solution: one call of the vim tool, as the tool makes it: the commands, one per line, then qall!,\n"
                "# sourced by one headless Vim in the workspace.\nset -euo pipefail\n"
                'cd "${MATERIALS_WORKSPACE:-/workspace/repo}"\nscript="$(mktemp)"\ntrap \'rm -f "${script}"\' EXIT\n'
                f"cat > \"${{script}}\" <<'VIM'\n{body}\nVIM\n"
                'vim -Nu NONE -i NONE -n -es -Z -S "${script}" </dev/null\n')
    count = "one call" if len(calls) == 1 else f"{len(calls)} calls"
    header = (f"#!/usr/bin/env bash\n# Reference solution: {count} of the vim tool replayed in order, each as the tool makes it: its\n"
              "# commands, one per line, then qall!, sourced by one fresh headless Vim in the workspace. A call keeps what it wrote\n"
              "# even when Vim reports an error, as the tool does; the verifier decides.\nset -uo pipefail\n"
              'cd "${MATERIALS_WORKSPACE:-/workspace/repo}" || exit 1\nscript="$(mktemp)"\ntrap \'rm -f "${script}"\' EXIT\n')
    lines = [header]
    for number, call in enumerate(calls, start=1):
        end = "VIM"
        while end in call:  # a command line equal to the delimiter would end the script early
            end += "_"
        script = "\n".join([*call, "qall!"])
        lines.append(f"# call {number}\ncat > \"${{script}}\" <<'{end}'\n{script}\n{end}\n"
                     + 'vim -Nu NONE -i NONE -n -es -Z -S "${script}" </dev/null || true\n')
    return "".join(lines)


def repair_items(refusals: list[Refusal]) -> list[tuple[str, dict]]:
    """The refused proposals a model can repair, as the items of a fan-out in id order: each holds the proposal and
    Vim's reason. A proposal that only repeats an admitted task is not repairable and is left out."""
    made = []
    for r in sorted(refusals, key=lambda r: (r.title, r.reason)):
        if not r.proposal or "exists" in r.reason:
            continue
        name = fingerprint("repair", [r.title, r.reason, json.dumps(r.proposal, sort_keys=True)])[:16]
        made.append((name, {"proposal.json": r.proposal, "problem.txt": r.reason + "\n"}))
    return sorted(made, key=lambda m: m[0])


def review_fanout(admitted: list[Admitted]) -> list[tuple[str, dict]]:
    """The items a reviewer is shown: one per admitted task, or per step of a task written as steps."""
    return sorted(((item, {"review.json": shown}) for a in admitted for item, shown in review_items(a).items()),
                  key=lambda m: m[0])


def fix_items(admitted: list[Admitted], reviewed: dict[str, dict]) -> list[tuple[str, dict]]:
    """The tasks the reviewer did not find consistent, as the items of a repair fan-out: the proposal as written and what
    the reviewer found (for each step that failed), with the files after it, so that the author sees the difference."""
    made = []
    for a in sorted(admitted, key=lambda a: a.name):
        found = []
        for item, shown in review_items(a).items():
            answer = reviewed.get(item)
            if answer is not None and answer.get("verdict") == "ok":
                continue
            if answer is None:
                answer = {"verdict": "not reviewed", "why": "no answer"}
            where = f"step {item.rsplit('.', 1)[1]}" if a.states else "the result"
            files = "".join(f"\n{name}:\n{text}" for name, text in shown["after"].items())
            found.append(f"The review found {where} does not match its requirement ({answer['verdict']}): {answer['why']}\n"
                         f"The files after it:\n{files}\n")
        if found:
            made.append((a.name, {"proposal.json": proposal_of(a.candidate), "problem.txt": "\n".join(found)}))
    return made
