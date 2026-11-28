# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Swedish Embedded AB implements solutions for independent, signed evaluation of models for its clients. If your team
# needs expertise in examination and verdicts then you can procure our services by sending an email to
# info@swedishembedded.com.
"""The examiner's command line: the flags every examination takes, and those of each command (README, "The Lua environment and the examiner")."""

from __future__ import annotations

import argparse
from pathlib import Path


def serving_parser() -> argparse.ArgumentParser:
    """The flags every examination takes: the exam, where its grades are kept and the servers to examine on."""
    serving = argparse.ArgumentParser(add_help=False)
    serving.add_argument("--collection", type=Path, required=True, help="the sealed exam's collection directory (holds collection.toml)")
    serving.add_argument("--protocol", default="direct-completion", help="the run protocol (the collection's environment declares which it supports)")
    serving.add_argument("--private", type=Path, required=True, help="the examiner's private directory (mode 700): item-level grades; never shared")
    serving.add_argument("--brain", type=Path, required=True, help="the build of the serving software the servers run (its sha256 is recorded in every verdict)")
    serving.add_argument("--api-key-file", type=Path, required=True, help="the file holding the servers' API key")
    serving.add_argument("--signing-key", type=Path, default=None, help="the private key verdicts are signed with (default: <private>/verdict.key; make one with `keygen`)")
    serving.add_argument("--models-dir", type=Path, default=None, help="the model store holding the base model (with --base-model: the served checkpoint's digests are checked)")
    serving.add_argument("--base-model", default=None, help="the base model id the servers list, for measuring the baseline (a candidate names its own)")
    serving.add_argument("--kv-cache", default="f32", choices=("f32", "bf16", "int8", "fp8"), help="the KV-cache tier every model is served at (recorded in the verdict)")
    serving.add_argument("--per-lineage", type=int, default=None, help="examine only the first N items of each family, in id order")
    serving.add_argument("--max-failure-rate", type=float, default=0.0, help="share of items either side may lose to a classified failure (timeout, server error, no reply, truncated, malformed) before the verdict is Invalid; such items leave the comparison on both sides")
    serving.add_argument("--thinking", default="off", choices=("off", "on"), help="a descriptive variant of the protocol: thinking on (recorded in every measurement's terms)")
    serving.add_argument("--samples", type=int, default=1, help="a descriptive variant: this many samples per item, graded by their majority answer")
    serving.add_argument("--temperature", type=float, default=0.0, help="the sampling temperature (the registered protocol is greedy, 0)")
    serving.add_argument("--max-tokens", type=int, default=2048, help="the token budget of a completion (the registered protocol's is 2048)")
    serving.add_argument("--endpoint", action="append", default=[], metavar="URL",
                         help="an OpenAI-compatible server serving the candidate (e.g. http://127.0.0.1:8811/v1); repeat it for a fleet: the items spread over all of them")
    serving.add_argument("--endpoints-file", type=Path, default=None, metavar="FILE", help="the same, one URL per line (blank lines and # comments ignored); adds to any --endpoint")
    serving.add_argument("--endpoint-ca", type=Path, default=None, metavar="FILE",
                         help="a PEM file of certificate authorities the endpoints' https:// certificates may chain to; added to the system's roots, never in place of verification")
    return serving


def build_parser() -> argparse.ArgumentParser:
    """The parser of the commands ``examine`` (a candidate against its predecessor), ``examine-groups`` (a group plan), ``candidates``
    (an inbox of candidates, an outbox of verdicts, a plan), ``keygen`` and ``verify``; abbreviations are refused, never quietly another flag."""
    serving = serving_parser()
    parser = argparse.ArgumentParser(prog="python -m materials.examination", allow_abbrev=False,
                                     description="The examiner: signed aggregate verdicts over a sealed exam, on servers someone else started")
    commands = parser.add_subparsers(dest="command", required=True)

    examine = commands.add_parser("examine", parents=[serving], allow_abbrev=False, help="examine a candidate against its predecessor: signed aggregate verdict")
    examine.add_argument("--candidate", type=Path, default=None, help="candidate.json of the candidate")
    examine.add_argument("--predecessor", type=Path, default=None, help="candidate.json of the predecessor (default: the baseline, the base model as it is)")
    examine.add_argument("--training-tasks", type=Path, default=None, help="the candidate's training material (JSONL), audited for overlap with the exam")
    examine.add_argument("--earlier-training-tasks", type=Path, action="append", default=[], help="material of the models the candidate was trained on top of (repeatable; the predecessor's whole material)")
    examine.add_argument("--predecessor-training-tasks", type=Path, action="append", default=[], help="material of a predecessor outside the candidate's own series, such as a control (repeatable; excluded with --exclude-training-overlap)")
    examine.add_argument("--exclude-training-overlap", action="store_true", help="decide on the items that match no training material of either compared model (needs --training-tasks)")
    examine.add_argument("--alpha", type=float, default=0.05, help="one-sided significance of the sign test")
    examine.add_argument("--out", type=Path, default=None, help="write the signed verdict here")
    examine.add_argument("--baseline-only", action="store_true", help="measure only the baseline on this build and print its item count")
    examine.add_argument("--null-replicate", action="store_true", help="measure the baseline afresh and issue the signed verdict of it against the stored baseline (A/A; needs --base-model)")

    groups = commands.add_parser("examine-groups", parents=[serving], allow_abbrev=False,
                                 help="compare groups of candidates by a group plan: bootstrap and family-clustered intervals of the difference of their mean share right")
    groups.add_argument("--plan", type=Path, required=True, help="the group plan (TOML)")
    groups.add_argument("--out", type=Path, required=True, help="write the signed verdict here")

    candidates = commands.add_parser("candidates", parents=[serving], allow_abbrev=False,
                                     help="examine every candidate of an inbox against its predecessor into an outbox, and decide a plan over the verdicts")
    candidates.add_argument("action", choices=("watch", "drain", "plan"), help="watch: keep examining as candidates arrive; drain: examine what is there; plan: the plan verdict of the outbox")
    candidates.add_argument("--plan", type=Path, required=True, help="the examination plan (TOML)")
    candidates.add_argument("--inbox", type=Path, required=True)
    candidates.add_argument("--outbox", type=Path, required=True)
    candidates.add_argument("--plan-verdict", type=Path, default=None, help="where the plan verdict is written (default: in the outbox)")

    keygen = commands.add_parser("keygen", allow_abbrev=False, help="make a signing key pair (never overwrites)")
    keygen.add_argument("path", type=Path, help="where the private key is written; its public half goes beside it as PATH.pub")

    verify = commands.add_parser("verify", allow_abbrev=False, help="check a verdict's signature with a public key")
    verify.add_argument("verdict", type=Path)
    verify.add_argument("--public-key", type=Path, required=True)
    return parser
