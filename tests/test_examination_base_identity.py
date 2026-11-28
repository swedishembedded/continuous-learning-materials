# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
"""Spec: the examiner knows the base it serves by the checkpoint's own files, under every naming rule brain has used, so a candidate
whose learner ran another brain build is matched by content, not refused because its build spelled the same base differently; a
candidate that names another base, or a server that answers with another base, is still refused."""

from __future__ import annotations

import hashlib
from pathlib import Path

from materials.examination.baseid import base_identities
from materials.examination.examine import audit_serving


def sha(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def checkpoint(root: Path) -> Path:
    files = {"config.json": b'{"a": 1}', "model-00001-of-00002.safetensors": b"w1", "model-00002-of-00002.safetensors": b"w2",
             "model.safetensors.index.json": b"{}", "tokenizer.json": b"t", "model-00001-of-00002.safetensors.sha256": b"x"}
    for name, data in files.items():
        (root / name).write_bytes(data)
    return root


def test_a_checkpoint_is_known_under_the_current_and_the_earlier_naming_rule(tmp_path: Path) -> None:
    ids = base_identities(checkpoint(tmp_path))
    # Current rule: `name=digest` lines of config.json, weight files and the index, in name order.
    current = sha("".join(f"{n}={sha(d)}\n" for n, d in [("config.json", b'{"a": 1}'), ("model-00001-of-00002.safetensors", b"w1"),
                                                          ("model-00002-of-00002.safetensors", b"w2"), ("model.safetensors.index.json", b"{}")]).encode())
    # Earlier rule: `name digest` lines of the weight files alone, in name order.
    earlier = sha("".join(f"{n} {sha(d)}\n" for n, d in [("model-00001-of-00002.safetensors", b"w1"),
                                                          ("model-00002-of-00002.safetensors", b"w2")]).encode())
    assert ids == frozenset({current, earlier})


def test_a_declared_base_named_by_another_build_is_matched_by_content_and_another_base_is_refused(tmp_path: Path) -> None:
    ids = base_identities(checkpoint(tmp_path))
    current, earlier = sorted(ids)
    served = {"serving": {"base_digests": {current: 3}, "adapter_digests": {"none": 3}}}
    assert audit_serving(None, served, "predecessor", earlier, ids) == []
    assert audit_serving(None, served, "predecessor", current, ids) == []
    other = sha(b"another base")
    assert any("not the checkpoint" in r for r in audit_serving(None, served, "predecessor", other, ids))
    elsewhere = {"serving": {"base_digests": {other: 3}, "adapter_digests": {"none": 3}}}
    assert any("answered with base" in r for r in audit_serving(None, elsewhere, "predecessor", current, ids))
