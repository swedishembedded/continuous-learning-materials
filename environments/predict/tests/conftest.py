# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
"""The generator accepts one Lua 5.1.5 binary, the pinned one (``predict.exam.PINNED``), and the pinned binary is not part of this
repository. The tests that draw an exam skip on a host that does not have it.

To check the generator on another build of Lua 5.1.5 (a distribution's ``lua5.1``), set ``PREDICT_LUA51=PATH`` and
``PREDICT_ACCEPT_ANY_LUA51=1``: the pin is then the digest of that binary for the test session. The fixed-seed digests the tests
compare with hold for any build that prints what the pinned one prints."""

import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from predict import exam, generate  # noqa: E402

if os.environ.get("PREDICT_ACCEPT_ANY_LUA51") == "1":
    interpreter = Path(os.environ.get("PREDICT_LUA51") or shutil.which("lua5.1") or "lua5.1")
    if interpreter.is_file():
        exam.PINNED["sha256"] = generate.sha256_file(interpreter.resolve())
