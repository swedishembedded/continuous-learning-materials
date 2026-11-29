# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
"""Running an operator as Splinter runs it, for the tests: its ``command`` with ``--request FILE``, in an environment of its
own (no virtualenv, no import path beyond the operator SDK), writing under the request's ``out``."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SDK = os.environ.get("SPLINTER_OPERATOR_SDK")
NEEDS_SDK = pytest.mark.skipif(SDK is None, reason="needs the operator SDK: splinter operator-sdk on PATH, or SPLINTER_OPERATOR_SDK=DIR")
REQUEST_SCHEMA = "splinter.operator-request/1"


def run(operator: str, tmp_path: Path, inputs: dict, parameters: dict | None = None, env: dict[str, str] | None = None,
        path: str | None = None) -> subprocess.CompletedProcess:
    """Run the operator ``operators/NAME.yaml`` as Splinter would: its ``command``, then ``--request`` with the request file;
    ``env`` holds the variables a machine grants it, ``path`` the ``PATH`` it finds its programs on (the caller's by default)."""
    command = yaml.safe_load((ROOT / "operators" / f"{operator}.yaml").read_text())["command"]
    out = tmp_path / "out"
    out.mkdir(exist_ok=True)
    request = tmp_path / "request.json"
    request.write_text(json.dumps({"schema": REQUEST_SCHEMA, "operator": operator, "params": parameters or {}, "inputs": inputs,
                                   "out": str(out), "repository": str(ROOT)}))
    program = str(ROOT / command[0].removeprefix("./"))
    return subprocess.run([program, *command[1:], "--request", str(request)], cwd=out, capture_output=True, text=True, check=False,
                          env={"PATH": path or os.environ["PATH"], "HOME": str(tmp_path), "TMPDIR": str(tmp_path), "PYTHONPATH": SDK or "",
                               **(env or {})})
