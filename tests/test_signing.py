# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
"""A verdict is signed with a private key only the examiner holds and verified with its public key, so a learner can check a
verdict and still cannot forge a Promote."""

from __future__ import annotations

import hashlib
import hmac
import stat
from pathlib import Path

import pytest

from materials.errors import UsageError
from materials.jsonio import canonical_bytes
from materials.signing import (
    SIGNATURE,
    generate_key,
    load_key,
    load_public_key,
    public_key_path,
    sign,
    verify,
)

DOCUMENT = {"schema": "materials.verdict/3", "verdict": "Reject", "reasons": ["no gain"], "tiers": {"b": {"delta": 0.0}}}


def test_a_generated_key_pair_keeps_the_private_half_private_and_is_never_overwritten(tmp_path: Path) -> None:
    path = tmp_path / "key"
    generate_key(path)
    public = public_key_path(path)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert public.read_text().strip() == load_public_key(public).public_bytes_raw().hex()
    assert load_key(path).public_key().public_bytes_raw() == load_public_key(public).public_bytes_raw()
    with pytest.raises(UsageError, match="exists"):
        generate_key(path)


def test_a_private_key_others_can_read_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "key"
    generate_key(path)
    path.chmod(0o640)
    with pytest.raises(UsageError, match="permissions"):
        load_key(path)


def test_a_shared_secret_file_is_not_a_signing_key(tmp_path: Path) -> None:
    path = tmp_path / "old"
    path.write_bytes(b"k" * 32)
    path.chmod(0o600)
    with pytest.raises(UsageError, match="materials.examination keygen"):
        load_key(path)


def test_the_public_key_verifies_and_any_change_breaks_it(tmp_path: Path) -> None:
    generate_key(tmp_path / "key")
    public = load_public_key(public_key_path(tmp_path / "key"))
    signed = sign(DOCUMENT, load_key(tmp_path / "key"))
    assert SIGNATURE not in DOCUMENT and signed[SIGNATURE]["alg"] == "ed25519" and verify(signed, public)
    assert not verify({**signed, "verdict": "Promote"}, public), "a Reject edited into a Promote"
    assert not verify({**signed, "tiers": {"b": {"delta": 0.3}}}, public), "a tampered aggregate"
    assert not verify({k: v for k, v in signed.items() if k != SIGNATURE}, public), "unsigned"


def test_a_signature_made_with_another_key_does_not_verify(tmp_path: Path) -> None:
    generate_key(tmp_path / "a")
    generate_key(tmp_path / "b")
    signed = sign(DOCUMENT, load_key(tmp_path / "a"))
    assert not verify(signed, load_public_key(public_key_path(tmp_path / "b")))
    assert signed[SIGNATURE]["key_id"] != sign(DOCUMENT, load_key(tmp_path / "b"))[SIGNATURE]["key_id"]


def test_a_document_with_a_shared_key_mac_is_not_a_signature(tmp_path: Path) -> None:
    generate_key(tmp_path / "key")
    mac = hmac.new(b"s" * 32, canonical_bytes(DOCUMENT), hashlib.sha256).hexdigest()
    shared = {**DOCUMENT, SIGNATURE: {"alg": "hmac-sha256", "key_id": "x", "value": mac}}
    assert not verify(shared, load_public_key(public_key_path(tmp_path / "key")))
