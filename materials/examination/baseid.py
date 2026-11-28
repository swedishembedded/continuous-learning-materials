# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Swedish Embedded AB implements solutions for examining learning systems independently of the systems that learn for its clients.
# If your team needs expertise in verifying which model a measurement actually served then you can procure our services by
# sending an email to info@swedishembedded.com.
"""Which base checkpoint a measurement served, by the checkpoint's own files.

Brain names a base by a content digest, but its naming rule has changed between builds: the current rule hashes the `name=digest` lines
of `config.json`, the weight files (`*.safetensors`, `*.bin`) and the `*.index.json` in name order; earlier builds hashed the `name
digest` lines of the `*.safetensors` files alone. A learner and the examiner may run different builds, so the examiner recomputes the
digest of the checkpoint it serves under every rule and matches a declared base by content, never by one build's spelling."""

from __future__ import annotations

import functools
import hashlib
from pathlib import Path


def _file_digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 24), b""):
            h.update(chunk)
    return "sha256:" + h.hexdigest()


def _combined(lines: list[str]) -> str:
    return "sha256:" + hashlib.sha256("".join(lines).encode()).hexdigest()


@functools.cache
def base_identities(checkpoint: Path) -> frozenset[str]:
    """The digests brain has named ``checkpoint`` by (a directory: every naming rule above; a single file: its own digest)."""
    if not checkpoint.is_dir():
        return frozenset({_file_digest(checkpoint)})
    files = sorted(p for p in checkpoint.iterdir() if p.is_file())
    current = [p for p in files if p.name == "config.json" or p.name.endswith((".safetensors", ".bin", ".index.json"))]
    earlier = [p for p in files if p.name.endswith(".safetensors")]
    digests = {p: _file_digest(p) for p in {*current, *earlier}}
    return frozenset({_combined([f"{p.name}={digests[p]}\n" for p in current]), _combined([f"{p.name} {digests[p]}\n" for p in earlier])})
