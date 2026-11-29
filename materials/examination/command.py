# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Swedish Embedded AB implements solutions for independent, signed evaluation of models for its clients. If your team
# needs expertise in examination and verdicts then you can procure our services by sending an email to
# info@swedishembedded.com.
"""The examiner's commands from their parsed arguments (``materials.examination.arguments``): each builds the examiner, examines and
writes the signed verdict, and returns whether it holds and the summary to show."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from materials.errors import UsageError
from materials.examination import candidates
from materials.examination.examine import audit_measurement, examine, grades_of, load_candidate, replicate_baseline, right_count
from materials.examination.groups import compare, load_group_plan
from materials.examination.plan import load_plan
from materials.examination.runtime import build_examiner
from materials.jsonio import atomic_write_bytes, dumps_pretty
from materials.signing import generate_key, load_public_key, verify

_SHOWN = ("valid", "invalid_reasons", "failures", "exclusion", "items_right", "predecessor_items_right", "wins", "losses", "p_one_sided", "step_holds",
          "integrity_flags")


def run_examination(args: argparse.Namespace, root: Path) -> tuple[bool, dict]:
    """One examination as ``args`` say, with ``root`` the repository; returns whether it holds and the summary to show."""
    ex = build_examiner(args, root, args.alpha, args.exclude_training_overlap)
    if args.baseline_only:  # the baseline on this build (kept privately; only the count is shown)
        record = grades_of(ex, None)
        audit, reasons, _ = audit_measurement(ex, record, "baseline")
        return not reasons, {"baseline_items_right": right_count(record), "items": len(ex.collection.items), "failures": audit["failures"],
                             "invalid_reasons": reasons, "brain_sha256": ex.brain_digest}
    if args.null_replicate:
        if not args.base_model:
            raise UsageError("--null-replicate needs --base-model (the base model id the server lists)")
        verdict = replicate_baseline(ex, args.base_model)
        if args.out:
            atomic_write_bytes(args.out, dumps_pretty(verdict))
        return verdict["valid"], {k: verdict[k] for k in _SHOWN}
    if args.candidate is None:
        raise UsageError("examine needs --candidate FILE (or --baseline-only, --null-replicate)")
    verdict = examine(ex, load_candidate(args.candidate), load_candidate(args.predecessor, provenance=False) if args.predecessor else None, args.training_tasks,
                      args.earlier_training_tasks, predecessor_material=args.predecessor_training_tasks)
    if args.out:
        atomic_write_bytes(args.out, dumps_pretty(verdict))
    return True, {k: verdict[k] for k in _SHOWN}


def run_groups(args: argparse.Namespace, root: Path) -> tuple[bool, dict]:
    """The group plan's comparisons over the exam."""
    plan = load_group_plan(args.plan)
    ex = build_examiner(args, root, 0.05, plan.exclude_training_overlap)
    verdict = compare(ex, plan)
    atomic_write_bytes(args.out, dumps_pretty(verdict))
    shown = {name: {k: c[k] for k in ("outcome", "difference", "interval", "compared")} for name, c in verdict["comparisons"].items()}
    return verdict["valid"], {"valid": verdict["valid"], "invalid_reasons": verdict["invalid_reasons"], "comparisons": shown}


def run_candidates(args: argparse.Namespace, root: Path) -> tuple[bool, dict]:
    """The inbox of candidates, the outbox of verdicts and the plan's verdict over them."""
    plan = load_plan(args.plan)
    ex = build_examiner(args, root, plan.alpha, plan.exclude_training_overlap)
    inbox, outbox = args.inbox.expanduser(), args.outbox.expanduser()
    if args.action == "plan":
        verdict = candidates.write_plan_verdict(plan, outbox, ex.key, args.plan_verdict)
        return True, {k: verdict[k] for k in ("series_succeeded", "series_failed", "plan_met")}
    if args.action == "drain":
        return True, {"verdicts_written": candidates.drain(ex, plan, inbox, outbox, print, args.plan_verdict)}
    candidates.watch(ex, plan, inbox, outbox, print, plan_verdict=args.plan_verdict)
    return True, {}


def run_keygen(args: argparse.Namespace, root: Path) -> tuple[bool, dict]:
    return True, {"public_key": str(generate_key(args.path))}


def run_verify(args: argparse.Namespace, root: Path) -> tuple[bool, dict]:
    holds = verify(json.loads(args.verdict.read_text()), load_public_key(args.public_key))
    return holds, {"signature_verifies": holds}


COMMANDS = {"examine": run_examination, "examine-groups": run_groups, "candidates": run_candidates, "keygen": run_keygen, "verify": run_verify}
