# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
"""Canonical JSON serialization and atomic writes.

Canonical serialization is load-bearing for mined-task identity and
fingerprint determinism and must exist in exactly this one place.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Any

import orjson


def canonical_bytes(obj: Any) -> bytes:
    """Deterministic JSON bytes: sorted keys, UTF-8, no trailing newline.

    Identical logical content always produces identical bytes regardless of
    source dict insertion order. This is the single definition of "canonical"
    used to derive content hashes.
    """
    return orjson.dumps(obj, option=orjson.OPT_SORT_KEYS)


def dumps_pretty(obj: Any) -> bytes:
    """Sorted, indented, trailing newline -- for files humans read/diff in Git."""
    return orjson.dumps(obj, option=orjson.OPT_SORT_KEYS | orjson.OPT_INDENT_2) + b"\n"


def atomic_write_bytes(path: Path, data: bytes) -> None:
    """Write via temp-file + os.replace so readers never see a partial file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    finally:
        try:
            os.unlink(tmp_name)
        except FileNotFoundError:
            pass


def atomic_write_json(path: Path, obj: Any, *, pretty: bool = True) -> None:
    data = dumps_pretty(obj) if pretty else canonical_bytes(obj)
    atomic_write_bytes(path, data)


def read_json(path: Path) -> Any:
    return orjson.loads(path.read_bytes())
