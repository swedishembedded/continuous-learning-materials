# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Swedish Embedded AB implements solutions for authoring hard, verified editing tasks outcome first
# for its clients. If your team needs expertise in generating realistic agent tasks whose results are
# proven reachable before they are asked for then you can procure our services by sending an email to
# info@swedishembedded.com.
"""Vim tasks outcome first: the result is proposed first, proven reachable by an attempt, and asked for last.

A model proposes starting files and the files a user wants in the end (an :class:`Outcome`), with private notes of the
changes in between and no commands. Each outcome becomes a *reproduce* task (:func:`reproduce`): the target is shown in
full and the agent must make the files exactly equal to it. An attempt that passes is a verified path from the start to
the target; its vim tool calls are read from its trajectory (:func:`tool_calls`) and replayed in a fresh workspace
(:func:`solution`): only a path Vim reproduces, byte for byte, survives, and only the calls that change a file are kept.
A model then writes the request a user would make (no commands, no copy of the target), and the *final* task is that
request over the starting files, graded against the target, whose reference is the replayed calls
(:func:`final_task`).

The machinery is ``manual_tasks``'s: the same file bounds, fingerprints, task layout and verifier; the replay is the vim
tool's own call (``vim_mcp.run_vim``), so a reference does what the attempt's calls did. The server's ``diff`` only
reads; its ``reset`` is replayed too (``vim_mcp.Original``): a full reset returns the replay to the start files and the
solution drops the calls before it, while a partial reset restores its files, and a solution that still needs one is
rejected, since a reference is pure Ex edits.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import os
import re
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from environments.vim import manual_tasks as manual
from environments.vim import vim_mcp

Rejected = manual.Rejected
Refusal = manual.Refusal

REPRODUCE = "manual-reproduce"
BACKWARD = "manual-backward"
GOAL_CHARS = (20, 600)
TITLE_CHARS = (3, 80)
CHANGES = (3, 8)
REQUEST_CHARS = (80, 2400)
# A request that holds this share of the target's new lines (of at least QUOTED_LINE characters) copies the answer.
QUOTED_LINE = 16
QUOTED_SHARE = 0.5
# A solution whose commands hold more than this share of the target's unchanged lines (of at least RETYPED_LINE
# characters) types the files again instead of editing them.
RETYPED_LINE = 12
RETYPED_SHARE = 0.5
# The reply the agent sees for a call it asked for but that never reached Vim.
NOT_RUN = "The call was not run"
# How the vim tool's reply ends when the call changed no file (``vim_mcp.change_report``).
UNCHANGED = "changes: no file changed"


@dataclass(frozen=True)
class Reset:
    """A call of the vim server's ``reset`` tool: restore ``files`` to the start (every file when empty)."""

    files: tuple[str, ...]


Call = tuple[str, ...] | Reset


@dataclass(frozen=True)
class Outcome:
    """A proposed result: the start files, the files the user wants, and the private notes of how they differ."""

    source: str
    title: str
    goal: str
    files: dict[str, str]
    target: dict[str, str]
    changes: tuple[str, ...]
    ideas: tuple[str, ...]


def outcomes(proposal: dict, source: str) -> tuple[list[Outcome], list[Refusal]]:
    """The outcomes of one proposal object (``{"tasks": [...]}``) and the refusals of those that are malformed."""
    good: list[Outcome] = []
    bad: list[Refusal] = []
    for raw in proposal.get("tasks", []) if isinstance(proposal, dict) else []:
        title = str(raw.get("title", "?")) if isinstance(raw, dict) else "?"
        try:
            good.append(_shape(raw, source))
        except Rejected as why:
            bad.append(Refusal(title, str(why), raw if isinstance(raw, dict) else {}))
    return good, bad


def _text(value: object, bounds: tuple[int, int], what: str) -> str:
    if not isinstance(value, str) or not bounds[0] <= len(value.strip()) <= bounds[1]:
        raise Rejected(f"the {what} is missing or outside its length bounds")
    return value.strip()


def _files(value: object, what: str) -> dict[str, str]:
    """A file map within ``manual_tasks``'s bounds, every non-empty file ending with a newline (Vim writes one)."""
    if not isinstance(value, dict) or not 1 <= len(value) <= manual.MAX_FILES:
        raise Rejected(f"between 1 and {manual.MAX_FILES} {what} files are needed")
    files = {}
    for name, text in value.items():
        if not isinstance(name, str) or not manual.NAME.match(name) or ".." in name:
            raise Rejected(f"{what} file name {name!r} is not a plain name")
        if not isinstance(text, str) or len(text.encode()) > manual.MAX_FILE_BYTES or "\0" in text:
            raise Rejected(f"{what} file {name!r} is not text within {manual.MAX_FILE_BYTES} bytes")
        if "\r" in text:
            raise Rejected(f"{what} file {name!r} has a carriage return; files end lines with a newline alone")
        files[name] = text if not text or text.endswith("\n") else text + "\n"
    return files


def _shape(raw: object, source: str) -> Outcome:
    if not isinstance(raw, dict):
        raise Rejected("a task is not an object")
    title = _text(raw.get("title"), TITLE_CHARS, "title")
    goal = _text(raw.get("goal"), GOAL_CHARS, "goal")
    files, target = _files(raw.get("files"), "start"), _files(raw.get("target"), "target")
    removed = sorted(set(files) - set(target))
    if removed:
        raise Rejected(f"the target removes {removed[0]!r}; the vim tool cannot delete a file, keep every start file")
    if len(target) > manual.MAX_FILES:
        raise Rejected(f"at most {manual.MAX_FILES} files in all")
    changes, ideas = raw.get("changes"), raw.get("ideas", [])
    if not isinstance(changes, list) or not all(isinstance(c, str) and c.strip() for c in changes) \
            or not CHANGES[0] <= len(changes) <= CHANGES[1]:
        raise Rejected(f"between {CHANGES[0]} and {CHANGES[1]} intended changes are needed")
    if not isinstance(ideas, list) or not all(isinstance(i, str) for i in ideas):
        raise Rejected("ideas must be a list of strings")
    return Outcome(source, title, goal, files, target, tuple(c.strip() for c in changes), tuple(ideas))


def diff(before: dict[str, str], after: dict[str, str]) -> str:
    """A unified diff of every file that differs, as the vim tool shows a change."""
    parts = []
    for name in sorted(set(before) | set(after)):
        old, new = before.get(name), after.get(name)
        if old == new:
            continue
        lines = difflib.unified_diff((old or "").splitlines(keepends=True), (new or "").splitlines(keepends=True),
                                     fromfile=f"a/{name}" if old is not None else "/dev/null", tofile=f"b/{name}", n=1)
        parts.append("".join(lines).rstrip("\n"))
    return "\n".join(parts)


def _shown(files: dict[str, str]) -> str:
    return "\n\n".join(f"`{n}`\n\n```text\n{t.rstrip(chr(10))}\n```" for n, t in files.items())


def reproduce_instruction(o: Outcome) -> str:
    """The request of a reproduce task: make the files exactly the target shown, by editing rather than retyping."""
    return ("Edit the files in the workspace with Vim so that they become exactly the target shown below, byte for byte: "
            "every line, space, blank line and the order of lines. Files the target lists that do not exist yet are "
            "created. Make the changes with Vim's editing commands (search, substitute, `:global`, `:normal`, ranges, "
            "registers, sorting, moving and copying lines); do not delete a file's text and type it again.\n\n"
            f"## Target\n\n{_shown(o.target)}\n\n## What differs\n\n```diff\n{diff(o.files, o.target)}\n```")


def _quoted(line: str) -> str:
    return "'" + line.replace("'", "''") + "'"


def rewrite(target: dict[str, str]) -> tuple[str, ...]:
    """One vim tool call that writes every target file whole: the reference of a reproduce task, which proves Vim can
    write the target exactly (an attempt must find an edit instead)."""
    commands: list[str] = []
    for name, text in target.items():
        commands += [f"edit {name}", "%delete _"]
        for number, line in enumerate(text.splitlines()):
            commands.append(f"call setline(1, {_quoted(line)})" if number == 0 else f"call append('$', {_quoted(line)})")
        commands.append("write")
    return tuple(commands)


def name_of(prefix: str, title: str, parts: list[object]) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40] or "task"
    return f"{prefix}-{hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()[:8]}-{slug}"


def reproduce(batch: list[Outcome], known: set[str] | None = None) -> tuple[list[manual.Admitted], list[Refusal]]:
    """The reproduce tasks of the outcomes that pass every gate, in a stable order, and the refusals of the others: the
    target must differ from the start, be new, and be what Vim writes when told to write it."""
    seen = known if known is not None else set()
    admitted: list[manual.Admitted] = []
    refused: list[Refusal] = []
    for o in sorted(batch, key=lambda o: (o.source, o.title, json.dumps([o.files, o.target], sort_keys=True))):
        try:
            if o.target == o.files:
                raise Rejected("the target changes nothing")
            by_outcome = manual.fingerprint("outcome", [json.dumps(o.files, sort_keys=True), json.dumps(o.target, sort_keys=True)])
            if by_outcome in seen:
                raise Rejected("a task with the same start and target exists")
            reference = rewrite(o.target)
            if replay(o.files, [reference])[0] != o.target:
                raise Rejected("Vim does not write the target exactly")
        except Rejected as why:
            refused.append(Refusal(o.title, str(why), proposal_of(o)))
            continue
        seen.add(by_outcome)
        candidate = manual.Candidate(o.source, o.title, reproduce_instruction(o), dict(o.files), (), o.ideas)
        admitted.append(manual.Admitted(candidate, dict(o.target), 0, name=name_of("reproduce", o.title, [o.files, o.target]),
                                        kind=REPRODUCE, calls=(reference,), origin=proposal_of(o)))
    return admitted, refused


def proposal_of(o: Outcome) -> dict:
    return {"title": o.title, "goal": o.goal, "files": o.files, "target": o.target, "changes": list(o.changes),
            "ideas": list(o.ideas), "source": o.source}


def _tool(name: str) -> str | None:
    """Which tool of the vim server a function name calls (``vim``, or ``<server>-vim`` as an agent names an MCP
    server's tool); None for any other."""
    for tool in (vim_mcp.TOOL, vim_mcp.DIFF_TOOL, vim_mcp.RESET_TOOL):
        if name == tool or name.endswith("-" + tool):
            return tool
    return None


def tool_calls(trajectory: dict, changed_only: bool = False) -> list[Call]:
    """The calls of the vim server an attempt made, in order: each ``vim`` call (its commands) and ``reset`` call (a
    :class:`Reset`) whose arguments the tool accepts and that was not refused before it ran; ``diff`` only reads and is
    left out. With ``changed_only``, without the calls whose reply says they changed no file (a replay then runs only
    what matters: a call Vim reports an error for costs it about a second)."""
    steps = trajectory.get("steps", []) if isinstance(trajectory, dict) else []
    replies = {r.get("source_call_id"): str(r.get("content", "")) for step in steps
               for r in (step.get("observation") or {}).get("results", []) or [] if isinstance(r, dict)}
    calls: list[Call] = []
    for step in steps:
        for call in step.get("tool_calls") or []:
            tool = _tool(str(call.get("function_name", "")))
            if tool not in (vim_mcp.TOOL, vim_mcp.RESET_TOOL):
                continue
            arguments = call.get("arguments")
            if isinstance(arguments, str):
                try:
                    arguments = json.loads(arguments)
                except json.JSONDecodeError:
                    continue
            if not isinstance(arguments, dict):
                continue
            try:  # the agent adds its own keys (an intent); the tool is given its own arguments
                made: Call = (tuple(vim_mcp.validate({"commands": arguments.get("commands")})) if tool == vim_mcp.TOOL
                              else Reset(vim_mcp.validate_files({k: v for k, v in arguments.items() if k == "files"})))
            except vim_mcp.ToolInputError:
                continue
            reply = replies.get(call.get("tool_call_id"), "")
            if reply.startswith(NOT_RUN) or (changed_only and reply.rstrip().endswith(UNCHANGED)):
                continue
            calls.append(made)
    return calls


def _read(root: Path) -> dict[str, str]:
    try:
        return manual.read_files(root)
    except UnicodeDecodeError:
        raise Rejected("the replay left a file that is not text") from None


@contextmanager
def _task_image_locale() -> Iterator[None]:
    """Run the vim tool, which inherits this process's environment, in the locale of the task image (``manual``'s
    ``TASK_IMAGE_LOCALE``), so a replay gives what the same calls give on the image."""
    saved = os.environ.get("LC_ALL")
    os.environ["LC_ALL"] = manual.TASK_IMAGE_LOCALE
    try:
        yield
    finally:
        if saved is None:
            os.environ.pop("LC_ALL", None)
        else:
            os.environ["LC_ALL"] = saved


def replay(files: dict[str, str], calls: list[Call]) -> tuple[dict[str, str], tuple[Call, ...]]:
    """The files the calls leave, each run as the vim server runs it on a fresh workspace holding ``files``, and the
    calls since the last full reset that changed a file (a call that only reads changes nothing, and nothing but
    written files outlives a call). A full reset returns the workspace to ``files``, so the calls before it are not
    part of the path; a partial reset restores its files and is kept when it changed one."""
    changed: list[Call] = []
    with tempfile.TemporaryDirectory(prefix="vim-backward-") as scratch:
        work = Path(scratch) / "workspace"
        work.mkdir()
        for name, text in files.items():
            manual.write_file(work / name, text)
        original = vim_mcp.Original(str(work))
        state = _read(work)
        for call in calls:
            if isinstance(call, Reset):
                original.reset(call.files)
            else:
                with _task_image_locale():
                    vim_mcp.run_vim(list(call), cwd=str(work))
            after = _read(work)
            if isinstance(call, Reset) and not call.files:
                changed.clear()
            elif after != state:
                changed.append(call)
            state = after
    return state, tuple(changed)


def _commands(calls: tuple[Call, ...] | list[Call]) -> list[str]:
    return [command for call in calls if not isinstance(call, Reset) for command in call]


def solution(start: dict[str, str], target: dict[str, str], calls: list[Call]) -> tuple[tuple[str, ...], ...]:
    """The vim calls of an attempt that change a file, after its last full reset, when Vim replaying them on the start
    files leaves exactly the target and they edit rather than type the files again. Raises :class:`Rejected`
    otherwise, and when the path needs a partial reset (a reference is pure Ex edits)."""
    result, changed = replay(start, calls)
    if result != target:
        raise Rejected("the solution does not reproduce the target when Vim replays it")
    if any(isinstance(call, Reset) for call in changed):
        raise Rejected("the solution needs a partial reset of the vim server, and a reference is pure Ex edits")
    unchanged = [line for line in {line for name, text in target.items() for line in text.splitlines()
                                   if line in set(start.get(name, "").splitlines())} if len(line.strip()) >= RETYPED_LINE]
    text = "\n".join(_commands(changed))
    if len(unchanged) >= 3 and sum(line in text for line in unchanged) > RETYPED_SHARE * len(unchanged):
        raise Rejected("the solution types the files again instead of editing them")
    return changed


def size(calls: tuple[Call, ...]) -> tuple[int, int]:
    """How long a solution is: the characters of its commands, then its number of calls."""
    return sum(len(c) for c in _commands(calls)), len(calls)


def describe_item(a: manual.Admitted, calls: tuple[tuple[str, ...], ...]) -> dict:
    """What the writer of the final request is shown: the start and the target, the private notes of the proposal, the
    difference and the commands of the shortest path an attempt found."""
    o = a.origin
    return {"title": o["title"], "goal": o["goal"], "changes": o["changes"], "ideas": o["ideas"], "source": o["source"],
            "before": a.candidate.files, "after": a.expected, "diff": diff(a.candidate.files, a.expected),
            "solution": [list(c) for c in calls]}


def request_problem(request: str, item: dict) -> str | None:
    """Why a request cannot be a task's instruction: its length, a command of the solution in it, or a copy of the
    target (a whole changed file, or most of the target's new lines)."""
    if not REQUEST_CHARS[0] <= len(request) <= REQUEST_CHARS[1]:
        return "the request is missing or outside its length bounds"
    for command in _commands([tuple(c) for c in item["solution"]]):
        if len(command) >= 6 and not manual.BOOKKEEPING.match(command) and command.strip() in request:
            return f"the request contains the solution's command {command.strip()!r}"
    before, after = item["before"], item["after"]
    for name, text in after.items():
        if text != before.get(name) and text.count("\n") >= 2 and text.strip() in request:
            return f"the request quotes the target {name!r} whole"
    new = {line.strip() for name, text in after.items() for line in text.splitlines()
           if line not in set(before.get(name, "").splitlines()) and len(line.strip()) >= QUOTED_LINE}
    if len(new) >= 3 and sum(line in request for line in new) > QUOTED_SHARE * len(new):
        return "the request quotes most of the target's new lines"
    return None


def final_task(item: dict, answer: dict, known: set[str]) -> manual.Admitted:
    """The final task of a described item and the request written for it: the request over the start files, graded
    against the target, with the replayed solution as its reference. Raises :class:`Rejected` when the request gives
    the answer away or says too little, when Vim no longer reproduces the target, or when the task exists."""
    request = answer.get("instruction") if isinstance(answer, dict) else None
    request = request.strip() if isinstance(request, str) else ""
    problem = request_problem(request, item)
    if problem:
        raise Rejected(problem)
    before, after = item["before"], item["after"]
    calls = tuple(tuple(c) for c in item["solution"])
    if solution(before, after, list(calls)) != calls:
        raise Rejected("the solution holds a call that changes nothing")
    by_text = manual.fingerprint("text", [request, json.dumps(before, sort_keys=True)])
    if by_text in known:
        raise Rejected("a task with the same request and files exists")
    known.add(by_text)
    title = answer.get("title") if isinstance(answer.get("title"), str) and answer["title"].strip() else item["title"]
    candidate = manual.Candidate(item["source"], title.strip()[:TITLE_CHARS[1]], request, dict(before),
                                 tuple(_commands(calls)), tuple(item.get("ideas", ())))
    return manual.Admitted(candidate, dict(after), manual.steps(candidate.commands),
                           name=name_of("backward", title, [request, before, after]), kind=BACKWARD, calls=calls)


ITEM = "describe.json"


def passed_calls(trials: Iterator[tuple[Path, dict]]) -> tuple[dict[str, list[list[Call]]], set[str]]:
    """The vim server calls that changed a file of every passed attempt among ``trials`` (each with the directory its
    trace path is under), by task name, read from its trajectory; and the names of the tasks some attempt passed (a passed
    attempt without a readable trajectory still counts as solved)."""
    paths: dict[str, list[list[Call]]] = {}
    solved: set[str] = set()
    for base, row in trials:
        if not (row.get("grade") or {}).get("passed"):
            continue
        name = row["task"].split("/")[-1]
        solved.add(name)
        trace = (row.get("trace") or {}).get("path")
        found = next((p for p in (base / trace, base.parent / trace) if p.is_file()), None) if trace else None
        if found is not None:
            paths.setdefault(name, []).append(tool_calls(json.loads(found.read_text()), changed_only=True))
    return paths, solved


def describe_items(admitted: list[manual.Admitted], trials: Iterator[tuple[Path, dict]]) -> tuple[list[tuple[str, dict]], list[tuple[str, str]]]:
    """The solved reproduce tasks as the items of a fan-out for the writer of the request: each with the shortest
    solution among its passed attempts (by the calls that changed a file) that Vim reproduces. A task no attempt solved,
    or whose every passing solution Vim does not reproduce or that typed the target again, is rejected with the reason."""
    paths, solved = passed_calls(trials)
    made, rejected = [], []
    for a in sorted(admitted, key=lambda a: a.name):
        best, reasons = None, []
        for calls in sorted(paths.get(a.name, []), key=lambda calls: size(tuple(calls))):
            try:  # the shortest that Vim reproduces; replaying the longer ones would cost Vim's time for nothing
                best = solution(a.candidate.files, a.expected, calls)
                break
            except Rejected as why:
                reasons.append(str(why))
        if best is None:
            reason = reasons[0] if reasons else ("no passed attempt has a readable trajectory" if a.name in solved
                                                 else "no attempt reproduced the target")
            rejected.append((a.name, reason))
            continue
        made.append((a.name, {ITEM: describe_item(a, best)}))
    return made, rejected


def final_tasks(items: list[tuple[str, dict]], answers: dict[str, dict]) -> tuple[list[manual.Admitted], list[Refusal]]:
    """The final tasks of the described items (each its id and its describe item) whose written request passes, and the
    refusals of the others."""
    known: set[str] = set()
    admitted, refused = [], []
    for item_id, item in items:
        answer = answers.get(item_id)
        try:
            if answer is None:
                raise Rejected("no request was written")
            admitted.append(final_task(item, answer, known))
        except Rejected as why:
            refused.append(Refusal(item_id, str(why), {}))
    return admitted, refused
