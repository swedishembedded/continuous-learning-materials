# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Swedish Embedded AB implements solutions for making evaluation verdicts that a proposer cannot forge for its clients. If your
# team needs expertise in tamper-evident evaluation gates then you can procure our services by sending an email to
# info@swedishembedded.com.
"""Signed verdicts: an Ed25519 signature over the verdict document with a private key only the examiner holds.

A verdict is the one thing that crosses from the examiner to a learner, and a promotion moves a release. The learner must be able to
check a verdict and must not be able to make one, so the examiner signs with a private key and the learner verifies with its public
half: the document carries ``signature`` (algorithm, the public key's id, the signature of the canonical document without it), and
whoever gates on a verdict verifies it with the public key alone (``python -m materials.examination verify``). ``python -m
materials.examination keygen`` writes a private key (PKCS#8 PEM, mode 600, never overwritten) and beside it ``<key>.pub``: one line,
the 32-byte public key in lower-case hex. Neither is read from the environment; neither is committed.

This repository holds no key. The verdicts published with the paper were signed with the examiner's private key, which is not
published, so a third party cannot verify them; the verdict computation is the same code, and a repetition signs its own verdicts
with its own key."""

from __future__ import annotations

import hashlib
import os
import stat
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from materials.errors import UsageError
from materials.jsonio import canonical_bytes

SIGNATURE = "signature"
ALGORITHM = "ed25519"
PUBLIC_SUFFIX = ".pub"


def public_key_path(path: Path) -> Path:
    """Where ``keygen`` writes the public half of the private key at ``path``."""
    return path.with_name(path.name + PUBLIC_SUFFIX)


def key_id(public: Ed25519PublicKey) -> str:
    """The public key's id a signature names: the first 16 hex digits of the sha256 of its 32 raw bytes."""
    return hashlib.sha256(public.public_bytes_raw()).hexdigest()[:16]


def _create(path: Path, data: bytes, mode: int) -> None:
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    except FileExistsError:
        raise UsageError(f"{path} exists: a signing key is never overwritten (every verdict signed with it would stop verifying)") from None
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(data)


def generate_key(path: Path) -> Path:
    """A new key pair: the private key at ``path`` (mode 0600) and its public half beside it; returns the public key's path.
    Neither existing file is ever overwritten."""
    path.parent.mkdir(parents=True, exist_ok=True)
    public_path = public_key_path(path)
    if public_path.exists():
        raise UsageError(f"{public_path} exists: a signing key is never overwritten (every verdict signed with it would stop verifying)")
    private = Ed25519PrivateKey.generate()
    _create(path, private.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()), 0o600)
    _create(public_path, (private.public_key().public_bytes_raw().hex() + "\n").encode(), 0o644)
    return public_path


def load_key(path: Path) -> Ed25519PrivateKey:
    """The private signing key at ``path``, readable by its owner alone."""
    try:
        mode = stat.S_IMODE(path.stat().st_mode)
        data = path.read_bytes()
    except OSError as exc:
        raise UsageError(f"{path}: cannot read the signing key ({exc})") from None
    if mode & 0o077:
        raise UsageError(f"{path} has permissions {mode:o}: a signing key must be readable by its owner alone (chmod 600)")
    try:
        key = serialization.load_pem_private_key(data, password=None)
    except (ValueError, TypeError) as exc:
        raise UsageError(f"{path}: not a signing key made by `python -m materials.examination keygen` ({exc})") from None
    if not isinstance(key, Ed25519PrivateKey):
        raise UsageError(f"{path}: not an Ed25519 key (made by `python -m materials.examination keygen`)")
    return key


def load_public_key(path: Path) -> Ed25519PublicKey:
    """The public key at ``path``: one line of 64 lower-case hex digits, as ``keygen`` writes it."""
    try:
        text = path.read_text().strip()
    except (OSError, UnicodeDecodeError) as exc:
        raise UsageError(f"{path}: cannot read the public key ({exc})") from None
    try:
        raw = bytes.fromhex(text)
        if len(raw) != 32:
            raise ValueError(f"{len(raw)} bytes")
        return Ed25519PublicKey.from_public_bytes(raw)
    except ValueError as exc:
        raise UsageError(f"{path}: not a public key written by `python -m materials.examination keygen` (64 hex digits: {exc})") from None


def _body(document: dict) -> bytes:
    return canonical_bytes({k: v for k, v in document.items() if k != SIGNATURE})


def sign(document: dict, key: Ed25519PrivateKey) -> dict:
    """``document`` with its signature (the input is not changed)."""
    return {**{k: v for k, v in document.items() if k != SIGNATURE},
            SIGNATURE: {"alg": ALGORITHM, "key_id": key_id(key.public_key()), "value": key.sign(_body(document)).hex()}}


def verify(document: dict, key: Ed25519PublicKey | Ed25519PrivateKey) -> bool:
    """Whether ``document`` carries a valid Ed25519 signature under ``key`` (a public key; a private key's holder verifies with
    its public half)."""
    public = key.public_key() if isinstance(key, Ed25519PrivateKey) else key
    signature = document.get(SIGNATURE)
    if not isinstance(signature, dict) or signature.get("alg") != ALGORITHM or not isinstance(signature.get("value"), str):
        return False
    try:
        public.verify(bytes.fromhex(signature["value"]), _body(document))
    except (InvalidSignature, ValueError):
        return False
    return True
