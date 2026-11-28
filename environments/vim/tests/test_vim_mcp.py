# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
"""The vim tool as an agent meets it: an MCP stdio server whose tool `vim` runs Ex commands in one fresh headless Vim,
beside `diff` and `reset`, which compare the working directory with the original the server found at its start and
restore it.

The last test is the claim a task set rests on: every task's reference answer is one call of this tool, and that
call, made through the server, turns the task's starting files into exactly its expected files. It runs over every
Harbor task found under ``$MATERIALS_TASKS`` (default ``tasks/``, where the README puts the published datasets) and is
skipped when there is none."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ENVIRONMENT = Path(__file__).resolve().parents[1]
SERVER = ENVIRONMENT / "vim_mcp.py"
COLLECTION = Path(os.environ.get("MATERIALS_TASKS", ENVIRONMENT.parents[1] / "tasks"))
TASKS = sorted(path.parent for path in COLLECTION.rglob("task.toml"))
sys.path.insert(0, str(ENVIRONMENT))
from vim_mcp import MAX_OUTPUT_CHARS, WRAPPER  # noqa: E402

if shutil.which("vim") is None:
    pytest.fail("the vim environment's tests need vim on PATH", pytrace=False)


class Server:
    def __init__(self, cwd: Path):
        self.process = subprocess.Popen([sys.executable, str(SERVER)], cwd=cwd, stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, text=True, env={"PATH": os.environ["PATH"]})
        self.ident = 0

    def request(self, method: str, params: dict | None = None) -> dict:
        self.ident += 1
        self.process.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.ident, "method": method, "params": params or {}}) + "\n")
        self.process.stdin.flush()
        reply = json.loads(self.process.stdout.readline())
        assert reply["id"] == self.ident
        return reply

    def vim(self, *commands: str) -> dict:
        return self.request("tools/call", {"name": "vim", "arguments": {"commands": list(commands)}})["result"]

    def call(self, tool: str, arguments: dict | None = None) -> dict:
        return self.request("tools/call", {"name": tool, "arguments": arguments if arguments is not None else {}})["result"]

    def close(self) -> None:
        self.process.stdin.close()
        assert self.process.wait(timeout=10) == 0


@pytest.fixture
def server(tmp_path: Path):
    started = Server(tmp_path)
    yield started
    started.close()


def text(result: dict) -> str:
    return result["content"][0]["text"]


def test_it_speaks_mcp_and_offers_vim_diff_and_reset(server: Server) -> None:
    assert server.request("server/discover")["error"]["code"] == -32601  # Sven then initialises
    initialised = server.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}})["result"]
    assert initialised["protocolVersion"] == "2025-06-18" and "tools" in initialised["capabilities"]
    tools = {tool["name"]: tool for tool in server.request("tools/list")["result"]["tools"]}
    assert list(tools) == ["vim", "diff", "reset"]
    assert list(tools["vim"]["inputSchema"]["properties"]) == ["commands"]
    assert list(tools["diff"]["inputSchema"]["properties"]) == ["files"] and not tools["diff"]["inputSchema"].get("required")
    assert list(tools["reset"]["inputSchema"]["properties"]) == ["files"] and not tools["reset"]["inputSchema"].get("required")
    assert "before" in tools["diff"]["description"] and "start over" in tools["reset"]["description"]
    assert server.request("tools/call", {"name": "shell", "arguments": {}})["error"]["code"] == -32602
    refused = server.request("tools/call", {"name": "vim", "arguments": {"commands": [], "files": ["x"]}})["result"]
    assert refused["isError"] and "commands" in text(refused)


def test_a_call_edits_files_reports_what_vim_said_and_keeps_only_what_was_written(server: Server, tmp_path: Path) -> None:
    (tmp_path / "main.txt").write_text("one\ntwo\n")
    shown = server.vim("args main.txt", "%print", "bogus")
    assert shown["isError"] and "one\ntwo" in text(shown) and "E492: Not an editor command: bogus" in text(shown)
    discarded = server.vim("args main.txt", "1delete")  # no write: the trailing qall! discards it
    assert not discarded["isError"] and (tmp_path / "main.txt").read_text() == "one\ntwo\n"
    written = server.vim("args main.txt", "%s/two/2/", "wqall")
    assert not written["isError"] and "written" in text(written) and (tmp_path / "main.txt").read_text() == "one\n2\n"


def test_the_same_call_in_the_same_state_answers_with_the_same_text(server: Server, tmp_path: Path) -> None:
    # A recorded trial is replayed by making its calls again; an error message naming a random scratch path would
    # differ on every replay.
    (tmp_path / "main.txt").write_text("one\ntwo\n")
    first, second = (text(server.vim("args main.txt", "bogus")) for _ in range(2))
    assert first == second and "E492" in first
    assert not re.search(r"vim-tool-[A-Za-z0-9_]{6,}", first), first


def test_every_reply_shows_what_the_call_changed(server: Server, tmp_path: Path) -> None:
    (tmp_path / "main.txt").write_text("one\ntwo\n")
    assert text(server.vim("args main.txt", "%print")).endswith("changes: no file changed")
    changed = text(server.vim("args main.txt", "2delete", "wqall"))
    assert "--- a/main.txt" in changed and "\n-two" in changed, changed
    created = text(server.vim("edit new.txt", "normal! ihello", "wqall"))
    assert "+++ b/new.txt" in created and "\n+hello" in created, created
    (tmp_path / "big.txt").write_text("".join(f"line {n}\n" for n in range(20000)))
    big = text(server.vim("args big.txt", "%s/line/row/", "wqall"))
    assert len(big) <= MAX_OUTPUT_CHARS and "big.txt" in big and "[changes cut at" in big


def test_a_call_may_hold_more_commands_than_vim_takes_as_arguments(server: Server, tmp_path: Path) -> None:
    (tmp_path / "count.txt").write_text("")
    result = server.vim("args count.txt", *[f"normal! o{n}" for n in range(12)], "1delete", "wqall")
    assert not result["isError"], text(result)
    assert (tmp_path / "count.txt").read_text() == "".join(f"{n}\n" for n in range(12))


def test_shell_commands_are_refused(server: Server, tmp_path: Path) -> None:
    result = server.vim("!touch escaped", "call system('touch escaped')", "r !ls")
    assert "E145" in text(result) and not (tmp_path / "escaped").exists()


@pytest.fixture
def started(tmp_path: Path):
    """A server started on a working directory that already holds the task's files, as the image starts it."""
    (tmp_path / "doc.md").write_text("# Title\nbody\n")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.c").write_text("int a;\n")
    started = Server(tmp_path)
    started.request("ping")  # answered once the server has read its original
    yield started
    started.close()


def test_diff_shows_every_change_since_the_start_and_says_when_there_is_none(started: Server, tmp_path: Path) -> None:
    assert text(started.call("diff")) == "no change from the original"
    started.vim("args doc.md", "call setline(1, 'overwritten')", "wqall")
    started.vim("args src/a.c", "1delete", "wqall")
    started.vim("edit new.txt", "normal! ihello", "wqall")
    shown = started.call("diff")
    assert not shown["isError"]
    whole = text(shown)
    assert "--- a/doc.md\n+++ b/doc.md" in whole and "\n-# Title\n+overwritten" in whole, whole
    assert "--- a/src/a.c" in whole and "--- /dev/null\n+++ b/new.txt" in whole, whole
    only = text(started.call("diff", {"files": ["doc.md"]}))
    assert "doc.md" in only and "a.c" not in only and "new.txt" not in only, only
    assert "a.c" in text(started.call("diff", {"files": ["src"]})), "a directory names the files under it"
    started.vim("args doc.md", "call setline(1, '# Title')", "wqall")
    assert "doc.md" not in text(started.call("diff")), "a file edited back to its original bytes is unchanged"


def test_reset_restores_one_file_or_everything_and_removes_created_files(started: Server, tmp_path: Path) -> None:
    started.vim("args doc.md", "call setline(1, 'overwritten')", "wqall")
    started.vim("args src/a.c", "1delete", "wqall")
    started.vim("edit new.txt", "normal! ihello", "wqall")
    started.vim("call mkdir('made/deep', 'p')", "edit made/deep/x.txt", "normal! ix", "wqall")
    one = started.call("reset", {"files": ["doc.md"]})
    assert not one["isError"] and (tmp_path / "doc.md").read_text() == "# Title\nbody\n"
    assert text(one).startswith("changes:\n--- a/doc.md") and "\n+# Title" in text(one) and "a.c" not in text(one)
    assert (tmp_path / "src" / "a.c").read_text() == "" and (tmp_path / "new.txt").exists()
    everything = text(started.call("reset"))
    assert "+++ /dev/null" in everything and "src/a.c" in everything, everything
    assert sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*")) == ["doc.md", "src", "src/a.c"]
    assert (tmp_path / "src" / "a.c").read_text() == "int a;\n"
    assert text(started.call("diff")) == "no change from the original"
    assert text(started.call("reset")) == "changes: no file changed"


def test_a_file_removed_since_the_start_is_restored(started: Server, tmp_path: Path) -> None:
    (tmp_path / "doc.md").unlink()
    assert "+++ /dev/null" in text(started.call("diff"))
    assert "+++ b/doc.md" in text(started.call("reset", {"files": ["doc.md"]}))
    assert (tmp_path / "doc.md").read_text() == "# Title\nbody\n"


@pytest.mark.parametrize("arguments", [
    {"files": ["../outside"]}, {"files": ["/etc/passwd"]}, {"files": ["src/../../x"]}, {"files": "doc.md"},
    {"files": [7]}, {"files": ["a\0b"]}, {"commands": ["1"]}, {"files": [], "all": True},
])
@pytest.mark.parametrize("tool", ["diff", "reset"])
def test_diff_and_reset_refuse_unknown_keys_and_paths_outside_the_working_directory(started: Server, tmp_path: Path,
                                                                                   tool: str, arguments: dict) -> None:
    (tmp_path / "doc.md").write_text("changed\n")
    refused = started.call(tool, arguments)
    assert refused["isError"], text(refused)
    assert (tmp_path / "doc.md").read_text() == "changed\n", "a refused call changes nothing"


def test_diff_and_reset_answer_the_same_call_in_the_same_state_with_the_same_text(tmp_path: Path) -> None:
    replies = []
    for run in ("one", "two"):
        root = tmp_path / run
        root.mkdir()
        (root / "doc.md").write_text("# Title\nbody\n")
        server = Server(root)
        try:
            server.vim("args doc.md", "2delete", "wqall")
            server.vim("edit b.txt", "normal! ib", "wqall")
            replies.append([text(server.call("diff")), text(server.call("reset"))])
        finally:
            server.close()
    assert replies[0] == replies[1]


def files(path: Path) -> dict[str, bytes]:
    return {p.relative_to(path).as_posix(): p.read_bytes() for p in sorted(path.rglob("*")) if p.is_file()}


def reference_commands(task: Path, tmp_path: Path) -> list[str]:
    """The Ex commands of the task's reference answer, read by running solve.sh against a vim that records its argv
    and the script it is given."""
    fake = tmp_path / "bin" / "vim"
    fake.parent.mkdir(parents=True, exist_ok=True)
    fake.write_text(f"#!{sys.executable}\nimport json, os, sys\n"
                    "script = open(sys.argv[-1]).read() if sys.argv[-2:-1] == ['-S'] else None\n"
                    "open(os.environ['ARGV_OUT'], 'w').write(json.dumps([sys.argv[1:], script]))\n")
    fake.chmod(0o755)
    out = tmp_path / "argv.json"
    env = {**os.environ, "PATH": f"{fake.parent}:{os.environ['PATH']}", "ARGV_OUT": str(out), "MATERIALS_WORKSPACE": str(tmp_path)}
    subprocess.run(["bash", str(task / "solution" / "solve.sh")], env=env, check=True)
    argv, script = json.loads(out.read_text())
    assert argv[:-1] == [*WRAPPER[1:], "-S"] and script is not None, f"{task.name}: solve.sh does not run the tool's own vim"
    lines = script.split("\n")
    assert lines[-2:] == ["qall!", ""], f"{task.name}: not one tool call"
    return lines[:-2]


@pytest.mark.skipif(not TASKS, reason="no Harbor tasks under $MATERIALS_TASKS (default tasks/)")
@pytest.mark.parametrize("task", TASKS or [Path()], ids=lambda task: task.name or "none")
def test_every_reference_answer_is_one_tool_call_that_yields_the_expected_files(task: Path, tmp_path: Path) -> None:
    commands = reference_commands(task, tmp_path / "probe")
    workspace = tmp_path / "workspace"
    shutil.copytree(task / "environment" / "workspace", workspace)
    assert files(workspace) != files(task / "tests" / "expected"), "doing nothing must not pass"
    server = Server(workspace)
    try:
        result = server.vim(*commands)
    finally:
        server.close()
    assert not result["isError"], text(result)
    assert files(workspace) == files(task / "tests" / "expected")
