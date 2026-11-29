# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
"""The examiner end to end: ``python -m materials.examination``, and the same examiner as Splinter's ``exam.sealed`` operator,
against a stand-in OpenAI-compatible server that answers the exam's programs (``print(N)`` prints ``N``) right or wrong by the model
it is asked for, then checks the signed verdict."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from materials.examination.__main__ import main
from materials.signing import load_public_key, verify
from tests.operator_run import NEEDS_SDK, run

ROOT = Path(__file__).resolve().parents[1]
BASE, CANDIDATE, ADAPTER = "base-model", "base-model:candidate", "sha256:" + "a" * 64
WORDS = [f"f{n % 4}" for n in range(24)]


class Server(BaseHTTPRequestHandler):
    """The base model is right on the even programs, the candidate on every one."""

    def log_message(self, *_args) -> None:
        pass

    def reply(self, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:  # noqa: N802
        assert self.headers["Authorization"] == "Bearer key"
        self.reply({"data": [{"id": BASE}, {"id": CANDIDATE, "adapter": {"digest": ADAPTER}}]})

    def do_POST(self) -> None:  # noqa: N802
        request = json.loads(self.rfile.read(int(self.headers["content-length"])))
        number = int(re.search(r"print\((\d+)\)", request["messages"][0]["content"]).group(1))
        right = request["model"] == CANDIDATE or number % 2 == 0
        adapter = {"digest": ADAPTER} if request["model"] == CANDIDATE else None
        self.reply({"choices": [{"message": {"content": f"```\n{number if right else number + 1}\n```"}, "finish_reason": "stop"}],
                    "brain": {"base_digest": "sha256:" + "b" * 64, "adapter": adapter}})


@pytest.fixture
def endpoint():
    server = HTTPServer(("127.0.0.1", 0), Server)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}/v1"
    server.shutdown()


def exam_collection(root: Path) -> Path:
    exam = root / "mini.jsonl"
    rows = [{"family": WORDS[n], "instruction": f"What does this print?\n\n```lua\nprint({n})\n```", "reference": str(n)} for n in range(24)]
    exam.write_text("".join(json.dumps(r) + "\n" for r in rows))
    (root / "mini.provenance.json").write_text(json.dumps({"language": "lua51", "sealed": True}))
    collection = root / "predict-mini"
    collection.mkdir()
    (collection / "collection.toml").write_text(
        f'generator = "predict"\n[inputs]\nexam = "{exam}"\nexam_sha256 = "{hashlib.sha256(exam.read_bytes()).hexdigest()}"\n')
    return collection


def test_a_candidate_is_examined_against_the_baseline_and_the_verdict_is_signed_aggregates(tmp_path: Path, endpoint: str, capsys) -> None:
    private = tmp_path / "private"
    (tmp_path / "key").write_text("key\n")
    candidate = tmp_path / "candidate.json"
    candidate.write_text(json.dumps({"series": "s", "step": 1, "base": BASE, "adapter": str(tmp_path / "adapter"), "adapter_digest": ADAPTER,
                                     "base_digest": "sha256:" + "b" * 64, "proposer_commit": "p", "brain_commit": "b"}))
    assert main(["keygen", str(private / "verdict.key")]) == 0
    serving = ["--collection", str(exam_collection(tmp_path)), "--private", str(private), "--brain", str(tmp_path / "key"),
               "--api-key-file", str(tmp_path / "key"), "--endpoint", endpoint, "--base-model", BASE]
    verdict_file = tmp_path / "verdict.json"
    assert main(["examine", *serving, "--candidate", str(candidate), "--out", str(verdict_file)]) == 0
    verdict = json.loads(verdict_file.read_text())
    assert verdict["valid"] and verdict["items_right"] == 24 and verdict["predecessor_items_right"] == 12
    assert (verdict["wins"], verdict["losses"], verdict["step_holds"]) == (12, 0, True)
    assert verdict["collection"]["sealed"] and verdict["burn"]["exam_sha256"] == verdict["collection"]["exam_sha256"]
    assert "reference" not in json.dumps(verdict) and "instruction" not in json.dumps(verdict), "a verdict holds aggregates only"
    public = private / "verdict.key.pub"
    assert verify(verdict, load_public_key(public))
    assert main(["verify", str(verdict_file), "--public-key", str(public)]) == 0
    verdict_file.write_text(json.dumps({**verdict, "items_right": 12}))
    assert main(["verify", str(verdict_file), "--public-key", str(public)]) == 1, "an edited verdict does not verify"
    assert main(["examine", *serving, "--baseline-only"]) == 0
    assert '"baseline_items_right": 12' in capsys.readouterr().out


@NEEDS_SDK
def test_the_examiner_is_splinters_examiner_of_a_protected_plan(tmp_path: Path, endpoint: str) -> None:
    """The ``exam.sealed`` operator examines the candidate Splinter hands it (``candidate/candidate.json`` as Splinter writes it,
    and a champion predecessor recording no builds) on the machine's sealed exam and servers, and writes the signed verdict."""
    private = tmp_path / "private"
    assert main(["keygen", str(private / "verdict.key")]) == 0
    (tmp_path / "key").write_text("key\n")
    candidate = tmp_path / "candidate"
    candidate.mkdir()
    (candidate / "candidate.json").write_text(json.dumps({"adapter": str(tmp_path / "adapter.safetensors"), "adapter_digest": ADAPTER,
                                                          "series": "lora", "step": 0, "proposer_commit": "splinter 0.3.0", "brain_commit": "b"}))
    grants = {"EXAMINER_COLLECTION": str(exam_collection(tmp_path)), "EXAMINER_PRIVATE": str(private), "EXAMINER_BRAIN": str(tmp_path / "key"),
              "EXAMINER_API_KEY_FILE": str(tmp_path / "key"), "EXAMINER_ENDPOINT": endpoint, "EXAMINER_BASE_MODEL": BASE}
    path = f"{Path(sys.executable).parent}:{os.environ['PATH']}"
    done = run("exam.sealed", tmp_path, {"candidate": [str(candidate)], "model": [str(tmp_path)]}, env=grants, path=path)
    assert done.returncode == 0, done.stdout + done.stderr
    verdict = json.loads((tmp_path / "out" / "verdict.json").read_text())
    assert verdict["schema"] == "materials.examination/2" and verdict["valid"] and verdict["step_holds"]
    assert verdict["candidate"]["adapter_digest"] == ADAPTER and verdict["predecessor"]["adapter_digest"] is None
    assert verify(verdict, load_public_key(private / "verdict.key.pub"))

    # Against a champion: its record names its adapter, not the builds that made it (a verdict records only the candidate's).
    predecessor = tmp_path / "predecessor"
    predecessor.mkdir()
    (predecessor / "predecessor.json").write_text(json.dumps({"adapter": str(tmp_path / "champion.safetensors"), "adapter_digest": ADAPTER,
                                                              "series": "lora", "step": 0}))
    done = run("exam.sealed", tmp_path, {"candidate": [str(candidate)], "predecessor": [str(predecessor)], "model": [str(tmp_path)]},
               env=grants, path=path)
    assert done.returncode == 0, done.stdout + done.stderr
    verdict = json.loads((tmp_path / "out" / "verdict.json").read_text())
    assert verdict["predecessor"]["adapter_digest"] == ADAPTER and verdict["kept_predecessor"]

    # A machine that grants the examiner nothing has no examiner: it says what is missing.
    done = run("exam.sealed", tmp_path, {"candidate": [str(candidate)], "model": [str(tmp_path)]}, path=path)
    assert done.returncode == 3 and "EXAMINER_COLLECTION" in done.stdout.splitlines()[-1]
