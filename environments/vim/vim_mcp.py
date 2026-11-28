#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Swedish Embedded AB implements solutions for measuring how well AI agents drive real
# developer tools for its clients. If your team needs expertise in agent tool interfaces
# and agent tool environments then you can procure our services by sending an email to
# info@swedishembedded.com.
"""The vim tool: an MCP server (stdio, line-delimited JSON-RPC, stdlib only) with three tools: ``vim``, ``diff`` and
``reset``.

``vim`` takes ``commands``, a list of Ex command lines, and runs them as one fresh headless Vim in the
server's working directory: written one per line, followed by ``qall!``, into a script outside the workspace that
Vim sources (Vim takes at most ten ``-c`` commands, a script any number)::

    vim -Nu NONE -i NONE -n -es -Z -S <script>   (stdin closed)

No file is open when the commands start (``:args FILE...`` or ``:edit FILE`` opens one), nothing but
the files written survives a call, the trailing ``qall!`` discards what was not written, and ``-Z``
(restricted mode) refuses every shell command, so the tool edits files and does nothing else. The
reply is what the commands printed (``:print``, ``:number``) and Vim's message history (errors,
``:echomsg``, write confirmations), captured from ``VimLeavePre`` into a file outside the workspace,
followed by what the call changed in the working directory: a unified diff of every file it created, changed or
removed, cut to a bound, or "no file changed".

At its start the server keeps the working directory's files as it finds them (the task's original state, read with
the change report's bounds). ``diff`` answers with a unified diff of the working directory against that original
(every file created, changed or removed since, cut like the change report), or "no change from the original";
``reset`` puts files back to their original bytes and removes the files created since (all of them, or the ``files``
named), and answers with what it restored as a change report. They are the agent's version control: the way to see
the cumulative change before declaring the work done, and to start over cleanly after a slip. The original lives only
in the server's memory, outside the agent's reach.

The same call in the same state answers with the same text, so a recorded trial can be replayed: the script and the
captured messages live in one fixed scratch directory (``<tmp>/vim-tool``, emptied before each call and held under a
lock), so Vim's messages never name a random path.
"""

from __future__ import annotations

import difflib
import fcntl
import json
import os
import shutil
import subprocess
import sys
import tempfile

WRAPPER = ("vim", "-Nu", "NONE", "-i", "NONE", "-n", "-es", "-Z")
TOOL = "vim"
DIFF_TOOL = "diff"
RESET_TOOL = "reset"
MAX_PATH_CHARS = 4096
NO_CHANGE = "no change from the original"
MAX_COMMANDS = 200
MAX_COMMAND_CHARS = 4096
TIMEOUT_SEC = 30
MAX_OUTPUT_CHARS = 32768
# Answered to an `initialize` asking for a revision this server does not name; Sven's newer
# `server/discover` probe is answered "method not found", after which it initialises instead.
PROTOCOL_VERSIONS = ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25")
MESSAGES_HEADER = "Messages maintainer:"
# The one scratch directory of every call: a fixed name, so the same call answers with the same text.
SCRATCH = os.path.join(tempfile.gettempdir(), "vim-tool")
# What the change report reads of the working directory: files up to this size, at most this many of them.
MAX_TRACKED_BYTES = 1 << 20
MAX_TRACKED_FILES = 2000
MAX_CHANGE_CHARS = 8192

DESCRIPTION = (
    "Run Ex commands in one fresh headless Vim: `vim -Nu NONE -i NONE -n -es -Z -S <script>` in the working "
    "directory, the script holding your commands one per line and then `qall!`. Each list item is one Ex command "
    "line, as typed after `:`, e.g. `args main.txt`, `1`, "
    "`normal! A world`, `%s/old/new/g`, `wqall`. No file is open at the start: open files with "
    "`:args FILE...` or `:edit FILE`. Nothing persists between calls except files you wrote: save "
    "with `:write`, `:wall` or `:wqall`; unsaved changes are discarded. Shell commands are disabled. "
    "To read a file, run e.g. `args main.txt` then `%print` (or `%list` to see tabs and line ends). "
    "The reply shows what the commands printed and Vim's messages, errors included, then a diff of every file "
    "the call created, changed or removed (or that no file changed). A failed command does not undo what earlier "
    "commands of the call wrote: use the `diff` tool to see everything changed since the start and the `reset` tool "
    "to restore files."
)
DIFF_DESCRIPTION = (
    "Show what you have changed so far: a unified diff of the working directory against the original files the task "
    "started with (every file created, changed or removed since), or that nothing changed. Optional `files` limits "
    "it to those paths (a directory names the files under it). Run it before you declare the work done, and check "
    "that every change it shows is one the task asked for and that nothing the task did not ask for was lost."
)
RESET_DESCRIPTION = (
    "Undo your changes: restore files to the bytes the task started with. Without `files` (or with an empty list) "
    "everything is restored and every file you created is removed; with `files`, only those paths (a directory names "
    "the files under it; a file you created is removed). The reply is a diff of what the reset changed. Use it to "
    "start over cleanly when an edit went wrong, instead of repairing it by hand."
)
FILES_SCHEMA = {
    "type": "array",
    "items": {"type": "string", "maxLength": MAX_PATH_CHARS},
    "maxItems": MAX_TRACKED_FILES,
    "description": "Paths relative to the working directory.",
}
DIFF_SCHEMA = {"type": "object", "properties": {"files": FILES_SCHEMA}, "additionalProperties": False}
RESET_SCHEMA = {"type": "object", "properties": {"files": FILES_SCHEMA}, "additionalProperties": False}
SCHEMA = {
    "type": "object",
    "properties": {
        "commands": {
            "type": "array",
            "items": {"type": "string", "maxLength": MAX_COMMAND_CHARS},
            "minItems": 1,
            "maxItems": MAX_COMMANDS,
            "description": "Ex command lines, run in order (one line each, no line breaks).",
        }
    },
    "required": ["commands"],
    "additionalProperties": False,
}


class ToolInputError(ValueError):
    """The arguments of a call are not a valid command list."""


def validate(arguments: object) -> list[str]:
    if not isinstance(arguments, dict) or set(arguments) != {"commands"}:
        raise ToolInputError("the arguments are exactly {\"commands\": [\"<Ex command>\", ...]}")
    commands = arguments["commands"]
    if not isinstance(commands, list) or not 1 <= len(commands) <= MAX_COMMANDS:
        raise ToolInputError(f"commands is a list of 1 to {MAX_COMMANDS} strings")
    for command in commands:
        if not isinstance(command, str) or len(command) > MAX_COMMAND_CHARS or any(c in command for c in "\0\n\r"):
            raise ToolInputError(f"every command is one line of at most {MAX_COMMAND_CHARS} characters "
                                 "(no NUL or line break; write a key such as Enter as a Vim escape, e.g. \"\\<CR>\" in :execute)")
    return commands


def validate_files(arguments: object) -> tuple[str, ...]:
    """The paths of a ``diff`` or ``reset`` call, normalised and sorted; empty means every file."""
    if arguments is None:
        arguments = {}
    if not isinstance(arguments, dict) or not set(arguments) <= {"files"}:
        raise ToolInputError("the arguments are {} or {\"files\": [\"<path>\", ...]}")
    paths = arguments.get("files", [])
    if not isinstance(paths, list) or len(paths) > MAX_TRACKED_FILES:
        raise ToolInputError(f"files is a list of at most {MAX_TRACKED_FILES} paths")
    found = set()
    for path in paths:
        if not isinstance(path, str) or not path or len(path) > MAX_PATH_CHARS or any(c in path for c in "\0\n\r"):
            raise ToolInputError(f"every path is a non-empty line of at most {MAX_PATH_CHARS} characters")
        rel = os.path.normpath(path)
        if os.path.isabs(rel) or rel == ".." or rel.startswith("../"):
            raise ToolInputError(f"{path!r} is outside the working directory; paths are relative to it")
        found.add("" if rel == "." else rel)
    return () if "" in found else tuple(sorted(found))


def _named(rel: str, paths: tuple[str, ...]) -> bool:
    return not paths or any(rel == p or rel.startswith(p + "/") for p in paths)


def script_text(commands: list[str]) -> str:
    """The script one call runs: its commands, one per line, then ``qall!``, which discards what was not written."""
    return "".join(f"{command}\n" for command in [*commands, "qall!"])


def snapshot(root: str) -> dict[str, bytes | None]:
    """The working directory's files by relative path: their bytes, or None for one too large to compare."""
    files: dict[str, bytes | None] = {}
    for base, dirs, names in os.walk(root):
        dirs.sort()
        for name in sorted(names):
            if len(files) >= MAX_TRACKED_FILES:
                return files
            path = os.path.join(base, name)
            if not os.path.isfile(path) or os.path.islink(path):
                continue
            rel = os.path.relpath(path, root)
            try:
                size = os.path.getsize(path)
                if size > MAX_TRACKED_BYTES:
                    files[rel] = None
                    continue
                with open(path, "rb") as handle:
                    files[rel] = handle.read()
            except OSError:
                continue
    return files


def change_report(before: dict[str, bytes | None], after: dict[str, bytes | None]) -> str:
    """A unified diff of every file the call created, changed or removed, cut at ``MAX_CHANGE_CHARS``."""
    return _bounded("changes:", _diffs(before, after)) or "changes: no file changed"


def _bounded(header: str, parts: list[str]) -> str:
    """The parts under ``header``, cut at ``MAX_CHANGE_CHARS``; empty when there are none."""
    if not parts:
        return ""
    text = header + "\n" + "\n".join(parts)
    if len(text) > MAX_CHANGE_CHARS:
        text = text[:MAX_CHANGE_CHARS] + f"\n[changes cut at {MAX_CHANGE_CHARS} characters]"
    return text


def _diffs(before: dict[str, bytes | None], after: dict[str, bytes | None]) -> list[str]:
    """One unified diff per file that differs between the two snapshots, in path order."""
    parts = []
    for rel in sorted(set(before) | set(after)):
        old, new = before.get(rel), after.get(rel)
        if rel in before and rel in after and old == new:
            continue
        if (rel in before and old is None) or (rel in after and new is None):
            parts.append(f"{rel}: changed (too large to show)")
            continue
        old_lines = (old or b"").decode("utf-8", errors="replace").splitlines(keepends=True)
        new_lines = (new or b"").decode("utf-8", errors="replace").splitlines(keepends=True)
        diff = difflib.unified_diff(old_lines, new_lines, fromfile=f"a/{rel}" if rel in before else "/dev/null",
                                    tofile=f"b/{rel}" if rel in after else "/dev/null", n=1)
        text = "".join(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n" for line in diff)
        parts.append(text.rstrip("\n"))
    return parts


class Original:
    """The working directory as the server found it at its start: the files (``snapshot``'s bounds) and directories.

    ``diff`` compares the working directory with it, ``reset`` restores it. A file too large to keep (``None``) is
    shown as changed but cannot be restored; when the snapshot hit ``MAX_TRACKED_FILES`` the original is incomplete,
    so a reset removes no file (a file it does not know may be an original one)."""

    def __init__(self, root: str):
        self.root = os.path.realpath(root)
        self.files = snapshot(self.root)
        self.complete = len(self.files) < MAX_TRACKED_FILES
        self.directories = {os.path.relpath(base, self.root) for base, _, _ in os.walk(self.root)}

    def _inside(self, rel: str) -> bool:
        """Whether the path stays in the working directory once the links on its way are followed."""
        full = os.path.realpath(os.path.join(self.root, os.path.dirname(rel)))
        return full == self.root or full.startswith(self.root + os.sep)

    def diff(self, paths: tuple[str, ...] = ()) -> str:
        """The working directory against the original (only ``paths``, when given)."""
        now = snapshot(self.root)
        keep = lambda files: {rel: data for rel, data in files.items() if _named(rel, paths)}  # noqa: E731
        return _bounded("changes from the original:", _diffs(keep(self.files), keep(now))) or NO_CHANGE

    def reset(self, paths: tuple[str, ...] = ()) -> tuple[str, bool]:
        """Restore ``paths`` (every file when empty) to their original bytes and remove the files created since;
        the reply is the change report of the reset, and whether some file could not be restored."""
        for rel in paths:
            if not self._inside(rel):
                raise ToolInputError(f"{rel!r} is outside the working directory")
        before = snapshot(self.root)
        problems = []
        for rel in sorted(set(self.files) | set(before)):
            if not _named(rel, paths) or (rel in self.files and before.get(rel, b"") == self.files[rel] and rel in before):
                continue
            path = os.path.join(self.root, rel)
            if rel not in self.files:
                if not self.complete:
                    problems.append(f"{rel}: not removed (the original holds more than {MAX_TRACKED_FILES} files)")
                    continue
                os.unlink(path)
                self._prune(os.path.dirname(rel))
            elif self.files[rel] is None:
                problems.append(f"{rel}: not restored (over {MAX_TRACKED_BYTES} bytes at the start)")
            elif not self._inside(rel):
                problems.append(f"{rel}: not restored (its directory now leads outside the working directory)")
            else:
                os.makedirs(os.path.dirname(path) or self.root, exist_ok=True)
                if os.path.islink(path):
                    os.unlink(path)
                with open(path, "wb") as handle:
                    handle.write(self.files[rel])
        report = change_report(before, snapshot(self.root))
        return ("\n".join([*problems, report]) if problems else report), bool(problems)

    def _prune(self, rel: str) -> None:
        """Remove the directories created since the start that a removal left empty."""
        while rel and rel not in self.directories:
            try:
                os.rmdir(os.path.join(self.root, rel))
            except OSError:
                return
            rel = os.path.dirname(rel)


def run_vim(commands: list[str], cwd: str | None = None) -> tuple[str, bool]:
    """Run one headless Vim over ``commands``; return the reply text and whether Vim reported an error."""
    root = cwd or os.getcwd()
    os.makedirs(os.path.dirname(SCRATCH), exist_ok=True)
    with open(SCRATCH + ".lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        shutil.rmtree(SCRATCH, ignore_errors=True)
        os.makedirs(SCRATCH)
        script, messages_path = os.path.join(SCRATCH, "commands.vim"), os.path.join(SCRATCH, "messages")
        with open(script, "w", encoding="utf-8") as handle:
            handle.write(script_text(commands))
        capture = (
            "augroup vim_tool | autocmd! | autocmd VimLeavePre * call writefile("
            f"split(execute('messages'), \"\\n\"), {json.dumps(messages_path)}) | augroup END"
        )
        before = snapshot(root)
        try:
            done = subprocess.run([*WRAPPER, "--cmd", capture, "-S", script], cwd=root, stdin=subprocess.DEVNULL,
                                  capture_output=True, timeout=TIMEOUT_SEC, check=False)
        except subprocess.TimeoutExpired:
            return (f"vim did not finish within {TIMEOUT_SEC} s and was stopped; nothing it had not written was kept\n"
                    + change_report(before, snapshot(root))), True
        except OSError as exc:
            return f"vim could not be started: {exc}", True
        messages = []
        if os.path.exists(messages_path):
            with open(messages_path, encoding="utf-8", errors="replace") as handle:
                messages = [line for line in handle.read().splitlines() if not line.startswith(MESSAGES_HEADER)]
        changes = change_report(before, snapshot(root))
    printed = done.stdout.decode("utf-8", errors="replace")
    parts = [f"exit status: {done.returncode}"]
    if printed:
        parts.append("output:\n" + printed.rstrip("\n"))
    if messages:
        parts.append("messages:\n" + "\n".join(messages))
    errors = done.stderr.decode("utf-8", errors="replace").strip()
    if errors:
        parts.append("stderr:\n" + errors)
    text = "\n".join(parts)
    budget = MAX_OUTPUT_CHARS - len(changes) - 1
    if len(text) > budget:
        text = text[:budget] + f"\n[reply cut at {budget} characters]"
    return text + "\n" + changes, done.returncode != 0


def handle(request: dict, original: Original) -> dict | None:
    """The response to one JSON-RPC message; None for a notification."""
    method, ident, params = request.get("method"), request.get("id"), request.get("params") or {}
    if ident is None:
        return None
    if method == "initialize":
        asked = params.get("protocolVersion")
        result = {
            "protocolVersion": asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[-1],
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "vim", "version": "1"},
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": [{"name": TOOL, "description": DESCRIPTION, "inputSchema": SCHEMA},
                            {"name": DIFF_TOOL, "description": DIFF_DESCRIPTION, "inputSchema": DIFF_SCHEMA},
                            {"name": RESET_TOOL, "description": RESET_DESCRIPTION, "inputSchema": RESET_SCHEMA}]}
    elif method == "tools/call":
        name, arguments = params.get("name"), params.get("arguments")
        if name not in (TOOL, DIFF_TOOL, RESET_TOOL):
            return _error(ident, -32602, f"unknown tool {name!r}; the tools are {TOOL!r}, {DIFF_TOOL!r} and {RESET_TOOL!r}")
        try:
            if name == TOOL:
                text, failed = run_vim(validate(arguments), cwd=original.root)
            elif name == DIFF_TOOL:
                text, failed = original.diff(validate_files(arguments)), False
            else:
                text, failed = original.reset(validate_files(arguments))
        except ToolInputError as exc:
            text, failed = str(exc), True
        result = {"content": [{"type": "text", "text": text}], "isError": failed}
    else:
        return _error(ident, -32601, f"method not found: {method}")
    return {"jsonrpc": "2.0", "id": ident, "result": result}


def _error(ident, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": ident, "error": {"code": code, "message": message}}


def serve(stdin=sys.stdin, stdout=sys.stdout, root: str | None = None) -> None:
    """Answer requests until stdin closes, against the working directory as it is now (the task's original)."""
    original = Original(root or os.getcwd())
    for line in stdin:
        if not line.strip():
            continue
        try:
            request = json.loads(line)
        except json.JSONDecodeError as exc:
            reply = _error(None, -32700, f"parse error: {exc}")
        else:
            reply = handle(request, original) if isinstance(request, dict) else _error(None, -32600, "invalid request")
        if reply is not None:
            stdout.write(json.dumps(reply) + "\n")
            stdout.flush()


if __name__ == "__main__":
    serve()
