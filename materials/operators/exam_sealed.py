# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Swedish Embedded AB implements solutions for independent, signed examination of retrained models for its clients. If your
# team needs expertise in examining models on exams the learner never sees then you can procure our services by sending an
# email to info@swedishembedded.com.
"""``exam.sealed``: the paper's examiner (``materials.examination``) as the examiner of a Splinter protected evaluation plan.

Splinter hands it the candidate (``candidate/candidate.json``: its adapter, the adapter's digest, the builds that made it), the
champion it is compared against when there is one (``predecessor/predecessor.json``), and the trained model's files, which the
examiner does not read: it asks the servers for the model whose adapter has the candidate's digest. It writes the verdict the
examiner signs as ``verdict.json``, which Splinter keeps only when it verifies under the plan's public key.

What the examination needs beyond the candidate is the examiner machine's, granted to this operator as variables: the sealed
exam's collection directory, the private directory (grades, burn records, the signing key), the serving build, the servers'
API key file and their endpoint, and optionally the base model the servers list and another signing key."""

from __future__ import annotations

import os
from pathlib import Path

import splinter_operator as op

from materials.examination.__main__ import main as examiner

# The examiner's options, from the variables the machine grants: (variable, option, required).
SETTINGS = (
    ("EXAMINER_COLLECTION", "--collection", True),
    ("EXAMINER_PRIVATE", "--private", True),
    ("EXAMINER_BRAIN", "--brain", True),
    ("EXAMINER_API_KEY_FILE", "--api-key-file", True),
    ("EXAMINER_ENDPOINT", "--endpoint", True),
    ("EXAMINER_BASE_MODEL", "--base-model", False),
    ("EXAMINER_SIGNING_KEY", "--signing-key", False),
)


def examine(request: op.Request) -> None:
    missing = [name for name, _, required in SETTINGS if required and not os.environ.get(name)]
    if missing:
        raise op.Rejected(f"this machine grants the examiner no {', '.join(missing)}")
    argv = ["examine"]
    for name, option, _ in SETTINGS:
        if os.environ.get(name):
            argv += [option, os.environ[name]]
    argv += ["--candidate", str(request.input("candidate") / "candidate.json"), "--out", str(request.out / "verdict.json")]
    if request.has("predecessor"):
        argv += ["--predecessor", str(request.input("predecessor") / "predecessor.json")]
    if examiner(argv) != 0:
        raise op.Rejected("the examiner issued no verdict (its reason is above)")
    if not (request.out / "verdict.json").is_file():
        raise op.Rejected("the examiner wrote no verdict")


if __name__ == "__main__":
    op.run(examine)
