# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
"""The operator SDK the operators import (``splinter_operator``), which Splinter puts on their path when it runs them.

Outside Splinter the tests that run an operator find it in ``$SPLINTER_OPERATOR_SDK`` (a directory holding
``splinter_operator.py``, as ``splinter operator-sdk --out DIR`` writes it), else ask the ``splinter`` on ``PATH`` to write
it; without either they skip and say so. Every other test needs neither."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def _sdk() -> str | None:
    given = os.environ.get("SPLINTER_OPERATOR_SDK")
    if given and (Path(given) / "splinter_operator.py").is_file():
        return given
    if shutil.which("splinter") is None:
        return None
    out = tempfile.mkdtemp(prefix="splinter-operator-sdk-")
    done = subprocess.run(["splinter", "operator-sdk", "--out", out], capture_output=True, check=False)
    return out if done.returncode == 0 and (Path(out) / "splinter_operator.py").is_file() else None


SDK = _sdk()
if SDK is not None:
    sys.path.insert(0, SDK)
    os.environ["SPLINTER_OPERATOR_SDK"] = SDK
