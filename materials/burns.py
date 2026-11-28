# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Swedish Embedded AB implements solutions for sealed exams that can decide only once for its clients. If your team needs
# expertise in evaluation that a learner cannot reuse until it passes then you can procure our services by sending an
# email to info@swedishembedded.com.
"""Burn records: a sealed exam is spent by the first verdict issued over it.

One record per sealed exam digest (``<burns>/<exam_sha256>.json``, mode 600), written once by the first verdict over the exam,
whichever command issued it (the examiner on the direct-completion protocol, a verdict on the agent protocol), and
never changed. It names the pair that verdict compared: the identities of the candidate and of its predecessor (an adapter's
digest; None for the base served as it is). Every later verdict over the exam carries the record, signed with the rest, so a
consumer that wants a fresh exam per decision accepts a verdict only when its burn names its own pair: the same pair examined
again finds its own burn, any other pair learns the exam was spent.
"""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path

from materials.jsonio import dumps_pretty


def burn(store: Path, exam_sha256: str, candidate: str | None, predecessor: str | None, collection: str | None = None) -> dict:
    """The burn record of the sealed exam ``exam_sha256``: written now when this is the first verdict over it, else the record the
    first one wrote."""
    path = store / f"{exam_sha256}.json"
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    record = {"exam_sha256": exam_sha256, "candidate": candidate, "predecessor": predecessor,
              "burned_at": datetime.now(UTC).isoformat(timespec="seconds")}
    if collection is not None:
        record["collection"] = collection
    # Written whole beside the record, then linked to its name: the link fails when another verdict burned the exam first, and a
    # reader never sees a half-written record.
    staged = path.with_name(f".{path.name}.{os.getpid()}")
    descriptor = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(dumps_pretty(record))
    try:
        os.link(staged, path)
    except FileExistsError:
        return json.loads(path.read_text())
    finally:
        staged.unlink()
    return record
