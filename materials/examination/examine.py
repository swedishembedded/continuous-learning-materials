# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Swedish Embedded AB implements solutions for examining learning systems independently of the systems that learn for its clients.
# If your team needs expertise in sealed, signed evaluation of self-improving models then you can procure our services by
# sending an email to info@swedishembedded.com.
"""Examining one candidate against a named predecessor over a sealed collection (README, "The Lua environment and the examiner").

A candidate is a ``candidate.json``: the base model, optionally an adapter file or a merged checkpoint directory, the flags it is served
with and the digests that identify it. Its predecessor is another candidate, or the baseline (the base model served as it is). Both are
served on the one build of the serving software and graded under one protocol. Item-level grades are kept in a private directory (mode 600
files); the verdict is aggregates only and is signed with ``materials.signing``."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from materials import burns
from materials.errors import UsageError
from materials.examination import overlap
from materials.examination.items import Collection
from materials.examination.protocols import (DIRECT_COMPLETION, FAILURES, INTEGRITY_STATUSES, OUTCOMES, RIGHT, STATUS, WRONG, Sampling, description,
                                             require_supported)
from materials.hashing import sha256_file
from materials.jsonio import atomic_write_bytes, dumps_pretty
from materials.signing import sign
from materials.stats import clustered_mean, paired_outcomes, sign_test_p, t_quantile

SCHEMA = "materials.examination/2"  # 2: signed with Ed25519 (was an HMAC); the burn record names its collection and lives in one store
DEFAULT_ALPHA = 0.05
BASELINE = "base"  # the grades file of the baseline
BURNS = "burns"  # the burn store under the private directory when the examiner is given none
# An exam defect or an examiner defect (an integrity status: invalid_task, verifier_error): never tolerated.
ALWAYS_INVALID = tuple(o for o in OUTCOMES if STATUS[o] in INTEGRITY_STATUSES)


@dataclass(frozen=True)
class Examiner:
    """Everything an examination needs that is not the candidate."""

    collection: Collection
    protocol: str
    private: Path
    brain_digest: str  # sha256 of the one build of the serving software every model is served on
    key: Ed25519PrivateKey  # the examiner's signing key (materials.signing)
    # Serve a candidate (None: the baseline) and grade every item: {"items": [{"id", "digest", "outcome", "detail"}, ...], ...} plus what
    # the serving recorded (kept with the grades).
    measure_model: Callable[[dict | None], dict]
    alpha: float = DEFAULT_ALPHA
    exclude_training_overlap: bool = False  # decide on the items no compared model was trained on (default: overlap is only flagged)
    max_failure_rate: float = 0.0  # the share of items either side may lose to a classified failure before the verdict is Invalid
    base_ids: frozenset[str] = frozenset()  # the served base checkpoint's digests under brain's naming rules (baseid); empty: unknown
    sampling: Sampling = Sampling()  # how each item is asked (default: the registered protocol)
    burns: Path | None = None  # the one burn store, shared with a verdict; None: <private>/burns

    @property
    def burn_store(self) -> Path:
        return self.burns if self.burns is not None else self.private / BURNS

    @property
    def terms(self) -> dict:
        """The protocol terms every measurement and verdict of this examiner records."""
        return description(self.collection.declaration, self.sampling)

    def __post_init__(self) -> None:
        require_supported(self.collection.declaration, self.protocol, self.collection.environment)
        if self.protocol != DIRECT_COMPLETION:
            raise UsageError(f"the examiner runs protocol {DIRECT_COMPLETION!r}; the agent protocol is run elsewhere and judged with a verdict")
        if not 0 <= self.max_failure_rate < 1:
            raise UsageError("the tolerated failure rate must be in [0, 1)")


def load_candidate(path: Path, provenance: bool = True) -> dict:
    """The candidate file at ``path``; with ``provenance``, the builds that made it are required (a predecessor's are not: a
    verdict records only the examined candidate's)."""
    try:
        candidate = json.loads(path.read_text())
    except (OSError, ValueError) as exc:
        raise UsageError(f"{path}: not a candidate ({exc})") from None
    if not isinstance(candidate, dict) or not (candidate.get("adapter_digest") or ("series" in candidate and "step" in candidate)):
        raise UsageError(f"{path}: a candidate names its series and step, or its adapter_digest")
    if not provenance:
        return candidate
    # Provenance a verdict records: which build of the proposing system and of brain made the candidate. Missing or under
    # another name is refused, never recorded as null.
    for field in ("proposer_commit", "brain_commit"):
        if not isinstance(candidate.get(field), str) or not candidate[field]:
            raise UsageError(f"{path}: a candidate names the commit that built it as {field!r} (a non-empty string)")
    return candidate


def identity(candidate: dict | None) -> str | None:
    """What makes a model this model: its adapter's digest (else its path); None for the base served as it is."""
    if candidate is None or not candidate.get("adapter"):
        return None
    return candidate.get("adapter_digest") or str(candidate["adapter"])


def _name(candidate: dict | None) -> str:
    if candidate is None:
        return BASELINE
    if "series" in candidate and "step" in candidate:
        return f"{candidate['series']}-{candidate['step']}"
    return str(candidate["adapter_digest"]).replace("sha256:", "")[:24]


def _grades_path(ex: Examiner, candidate: dict | None) -> Path:
    return ex.private / "grades" / f"{_name(candidate)}-{ex.brain_digest[:12]}-{ex.collection.exam_sha256[:12]}.json"


def _stored(ex: Examiner, candidate: dict | None) -> dict | None:
    path = _grades_path(ex, candidate)
    if not path.is_file():
        return None
    record = json.loads(path.read_text())
    same = (record.get("exam_sha256") == ex.collection.exam_sha256 and record.get("candidate") == identity(candidate)
            and record.get("protocol") == ex.protocol and record.get("protocol_terms") == ex.terms
            and isinstance(record.get("items"), list))
    return record if same else None


def grades_of(ex: Examiner, candidate: dict | None, predecessor: dict | None = None) -> dict:
    """The graded measurement of a candidate (the baseline for None), measured once per build, exam and protocol terms (a stored measurement
    graded under other terms, such as another rule for replies the token cap ended, is measured again). A candidate that is its
    predecessor's model has the predecessor's grades, not a second measurement of the same model."""
    stored = _stored(ex, candidate)
    if stored is not None:
        return stored
    if candidate is not None and identity(candidate) == identity(predecessor):
        return grades_of(ex, predecessor)
    measured = ex.measure_model(candidate)
    record = {**measured, "candidate": identity(candidate), "brain": ex.brain_digest, "exam_sha256": ex.collection.exam_sha256,
              "protocol": ex.protocol, "protocol_terms": ex.terms,
              "measured_at": datetime.now(UTC).isoformat(timespec="seconds")}
    path = _grades_path(ex, candidate)
    atomic_write_bytes(path, dumps_pretty(record))
    path.chmod(0o600)
    return record


def burn(ex: Examiner, candidate: dict | None, predecessor: dict | None) -> dict | None:
    """The burn record of the sealed exam ``ex`` examines over (``materials.burns``): the pair of the first verdict issued over it,
    by this command or by a verdict. Public material burns nothing (None)."""
    if not ex.collection.sealed:
        return None
    return burns.burn(ex.burn_store, ex.collection.exam_sha256, identity(candidate), identity(predecessor), ex.collection.name)


def right_count(record: dict) -> int:
    return sum(r["outcome"] == RIGHT for r in record["items"])


def _paired_gain(ex: Examiner, later: dict[str, bool], earlier: dict[str, bool], ids: list[str]) -> dict | None:
    """The paired change in the fraction right over ``ids`` with the family-clustered interval of a verdict (aggregates only);
    None when no item is compared."""
    if not ids:
        return None
    items = ex.collection.by_id
    values = [float(later[i]) - float(earlier[i]) for i in ids]
    clusters = [str(items[i].get("family", i)) for i in ids]
    mean = clustered_mean(values, clusters)
    return {"mean": mean.mean, "interval": None if mean.interval is None else list(mean.interval), "families": mean.clusters, "items": mean.items,
            "standard_error": mean.standard_error, "one_sided_lower": one_sided_lower(mean.mean, mean.standard_error, mean.clusters, ex.alpha)}


def one_sided_lower(mean: float, standard_error: float | None, families: int, alpha: float) -> float | None:
    """The lower bound of the one-sided ``1 - alpha`` family-clustered interval of a paired gain: the mean less the Student-t quantile on
    ``families - 1`` degrees of freedom times the cluster-robust standard error (``materials.stats.clustered_mean``); None without a spread."""
    if standard_error is None or families < 2:
        return None
    return mean - t_quantile(1 - alpha, families - 1) * standard_error


def _comparison(ex: Examiner, later: dict[str, bool], earlier: dict[str, bool], ids: list[str]) -> dict:
    """Items right of both sides, wins, losses, the sign test and the paired gain over ``ids``."""
    a, b = [later[i] for i in ids], [earlier[i] for i in ids]
    wins, losses = paired_outcomes(a, b)
    return {"items_right": sum(a), "predecessor_items_right": sum(b), "wins": wins, "losses": losses, "p_one_sided": sign_test_p(wins, losses),
            "paired_gain": _paired_gain(ex, later, earlier, ids)}


def audit_measurement(ex: Examiner, record: dict, side: str) -> tuple[dict, list[str], set[str]]:
    """One side's measurement against the expected item manifest: its completeness and failure counts (aggregates), the reasons it makes
    a verdict Invalid, and the ids it lost to a classified failure."""
    expected = ex.collection.manifest
    rows = record["items"]
    got: dict[str, dict] = {}
    duplicates = 0
    for row in rows:
        duplicates += row["id"] in got
        got[row["id"]] = row
    missing = len(expected.keys() - got.keys())
    extra = len(got.keys() - expected.keys())
    changed = sum(1 for i, digest in expected.items() if i in got and got[i]["digest"] != digest)
    unknown = sum(1 for r in got.values() if r["outcome"] not in (RIGHT, WRONG, *FAILURES))
    failures = Counter(r["outcome"] for i, r in got.items() if i in expected and r["outcome"] in FAILURES)
    reasons = []
    for count, what in ((missing, "expected item(s) missing"), (extra, "item(s) not in the exam"), (changed, "item(s) graded on another version"),
                        (duplicates, "item(s) graded twice"), (unknown, "item(s) with an outcome the examiner does not know")):
        if count:
            reasons.append(f"{side}: {count} {what}")
    for outcome in ALWAYS_INVALID:
        if failures[outcome]:
            reasons.append(f"{side}: {failures[outcome]} item(s) {outcome}")
    lost = {i for i, r in got.items() if i in expected and r["outcome"] in FAILURES}
    completeness = {"missing": missing, "extra": extra, "changed": changed, "duplicates": duplicates}
    return {"completeness": completeness, "failures": dict(sorted(failures.items()))}, reasons, lost


def _sha(digest: str | None) -> str | None:
    if not digest:
        return None
    return digest if digest.startswith("sha256:") else "sha256:" + digest


def serving_summary(graded, kv_cache: str) -> dict:
    """What a measurement was served with: the KV tier the examiner pinned and, counted over the replies, the base and adapter digests
    brain reported for each (``none`` for the base answering), and how many replies reported nothing."""
    base, adapter = Counter(), Counter()
    unreported = 0
    for g in graded:
        if g.served is None:
            unreported += 1
            continue
        if g.served.get("base_digest"):
            base[g.served["base_digest"]] += 1
        adapter[g.served.get("adapter_digest") or "none"] += 1
    return {"kv_cache": kv_cache, "base_digests": dict(base), "adapter_digests": dict(adapter), "unreported": unreported}


def audit_serving(model: dict | None, record: dict, side: str, declared_base: str | None,
                  base_ids: frozenset[str] = frozenset()) -> list[str]:
    """Reasons a side's measurement was not served as declared: every reply that names its model names this model's adapter (none for the
    base served as it is) and the declared base checkpoint, and at least one reply names it."""
    serving = record.get("serving")
    if not isinstance(serving, dict):
        return [f"{side}: the measurement records no serving (KV tier, served digests): it cannot be checked"]
    reasons = []
    expected = _sha(model.get("adapter_digest")) if model and model.get("adapter") else "none"
    adapters = set(serving.get("adapter_digests", {}))
    if not adapters:
        reasons.append(f"{side}: no reply reported the model that served it")
    elif adapters != {expected}:
        reasons.append(f"{side}: the server answered with adapter {sorted(adapters)}, not the declared {expected}")
    bases = set(serving.get("base_digests", {}))
    if base_ids:  # the examiner knows its served checkpoint by content: both the declaration and every reply must name it
        if declared_base and _sha(declared_base) not in base_ids:
            reasons.append(f"{side}: the declared base {_sha(declared_base)} is not the checkpoint the examiner serves under any naming rule")
        if bases - base_ids:
            reasons.append(f"{side}: the server answered with base {sorted(bases - base_ids)}, not the checkpoint the examiner serves")
    elif declared_base and bases - {_sha(declared_base)}:
        reasons.append(f"{side}: the server answered with base {sorted(bases)}, not the declared {_sha(declared_base)}")
    return reasons


def replicate_baseline(ex: Examiner, base: str) -> dict:
    """The null replicate (A/A): the baseline measured afresh in a separate serving, compared with the stored baseline measurement by the
    same rules as any candidate. A sound instrument does not let it hold; its wins and losses show the run-to-run discordance."""
    earlier = grades_of(ex, None)
    later = {**ex.measure_model(None), "candidate": None, "brain": ex.brain_digest, "exam_sha256": ex.collection.exam_sha256, "protocol": ex.protocol,
             "measured_at": datetime.now(UTC).isoformat(timespec="seconds")}
    path = ex.private / "grades" / f"{BASELINE}-replicate-{ex.brain_digest[:12]}-{ex.collection.exam_sha256[:12]}.json"
    atomic_write_bytes(path, dumps_pretty(later))
    path.chmod(0o600)
    return examine(ex, {"base": base, "series": "null", "step": "replicate"}, None, measured=(later, earlier))


def examine(ex: Examiner, candidate: dict, predecessor: dict | None, training_material: Path | None = None,
            earlier_material: Sequence[Path] = (), measured: tuple[dict, dict] | None = None, predecessor_material: Sequence[Path] = ()) -> dict:
    """The signed verdict of ``candidate`` against ``predecessor`` (None: the baseline; any other candidate, named by its series and step
    or its adapter digest, such as a control of another series).

    ``training_material`` is what this candidate trained on in its own step (audited for overlap); ``earlier_material`` is what the
    models it was trained on top of had trained on (for the previous step of its series: the predecessor's whole material; the baseline
    has none); ``predecessor_material`` is what a predecessor outside the candidate's own line trained on. When the examiner excludes
    training overlap, an item that matches any of these is not compared.

    The verdict is Invalid (``valid`` false, no counts, ``invalid_reasons`` saying why) when either side's measurement does not cover the
    exam's item manifest exactly, when an item's verifier refuses its truth or an outcome is unclassified, or when more items than the
    tolerated share ended in a classified failure (timeout, server error, no reply, truncated, malformed). Failed items are never wrong
    answers: within the tolerance they leave the comparison on both sides."""
    flags: list[str] = []
    burned = burn(ex, candidate, predecessor)
    adapter = candidate.get("adapter")
    declared = candidate.get("adapter_digest")
    if adapter and Path(adapter).is_file() and declared not in (None, f"sha256:{sha256_file(Path(adapter))}"):
        flags.append("adapter_digest_mismatch")
        return sign(_document(ex, candidate, predecessor, flags, ["the candidate's adapter file does not have its declared digest"],
                              replicate=measured is not None, burned=burned), ex.key)
    later, earlier = measured or (grades_of(ex, candidate, predecessor), grades_of(ex, predecessor))
    audits, reasons, lost = {}, [], set()
    declared_base = candidate.get("base_digest")
    served = (audit_serving(candidate, later, "candidate", declared_base, ex.base_ids)
              + audit_serving(predecessor, earlier, "predecessor", declared_base, ex.base_ids))
    if any("answered with" in r or "is not the checkpoint" in r for r in served):
        flags.append("served_model_mismatch")
    reasons += served
    tiers = {(r.get("serving") or {}).get("kv_cache") for r in (later, earlier)}
    if len(tiers) != 1:
        reasons.append(f"the sides were served with different KV caches: {sorted(map(str, tiers))}")
    bases = [set((r.get("serving") or {}).get("base_digests", {})) for r in (later, earlier)]
    if bases[0] and bases[1] and bases[0] != bases[1]:
        reasons.append(f"the sides were served on different bases: {sorted(bases[0])} and {sorted(bases[1])}")
    serving = {"kv_cache": next(iter(tiers)) if len(tiers) == 1 else None,
               "base_digest": next(iter(bases[0] | bases[1])) if len(bases[0] | bases[1]) == 1 else None,
               "candidate_adapter_digest": _sha(candidate.get("adapter_digest")) if candidate.get("adapter") else None}
    for side, record in (("candidate", later), ("predecessor", earlier)):
        audits[side], why, gone = audit_measurement(ex, record, side)
        reasons += why
        lost |= gone
        rate = len(gone) / len(ex.collection.items)
        if gone and rate > ex.max_failure_rate:
            counts = ", ".join(f"{n} {o}" for o, n in audits[side]["failures"].items())
            reasons.append(f"{side}: {len(gone)} of {len(ex.collection.items)} items failed ({counts}), above the tolerated {ex.max_failure_rate:.1%}")
    comments = ex.collection.comment_pattern
    counts = None
    if training_material is not None and training_material.is_file():
        counts = overlap.audit(training_material, ex.collection.items, comments)
        if counts["exact_matches"] or counts["near_duplicates"]:
            flags.append("training_material_overlaps_collection")
    else:
        flags.append("no_training_material_to_audit")
    excluded = None
    if ex.exclude_training_overlap:
        materials = [p for p in (training_material, *earlier_material, *predecessor_material) if p is not None]
        if not materials or any(not p.is_file() for p in materials):
            flags.append("training_material_incomplete_for_exclusion")
        present = [p for p in dict.fromkeys(materials) if p.is_file()]
        excluded = overlap.matching_ids(present, ex.collection.items, comments)
    failures = {**{side: audits[side]["failures"] for side in audits}, "tolerated_rate": ex.max_failure_rate, "excluded": len(lost)}
    completeness = {"expected_items": len(ex.collection.items), **{side: audits[side]["completeness"] for side in audits}}
    if reasons:
        return sign(_document(ex, candidate, predecessor, flags, reasons, counts, failures=failures, completeness=completeness, serving=serving,
                              replicate=measured is not None, burned=burned), ex.key)
    grades = ({r["id"]: r["outcome"] == RIGHT for r in later["items"]}, {r["id"]: r["outcome"] == RIGHT for r in earlier["items"]})
    return sign(_document(ex, candidate, predecessor, flags, [], counts, grades, excluded, lost, failures, completeness, serving,
                          measured is not None, burned), ex.key)


def _document(ex: Examiner, candidate: dict, predecessor: dict | None, flags: list[str], invalid: list[str], counts: dict | None = None,
              grades=None, excluded: set[str] | None = None, lost: set[str] = frozenset(), failures: dict | None = None,
              completeness: dict | None = None, serving: dict | None = None, replicate: bool = False, burned: dict | None = None) -> dict:
    kept = not replicate and identity(candidate) == identity(predecessor)
    document = {
        "schema": SCHEMA, "role": "null_replicate" if replicate else "candidate",
        **{k: candidate[k] for k in ("series", "step") if k in candidate},
        "candidate": {k: candidate.get(k) for k in ("base", "base_digest", "adapter_digest", "proposer_commit", "brain_commit")},
        "predecessor": {"kind": "baseline" if predecessor is None else "candidate", "adapter_digest": None if predecessor is None else predecessor.get("adapter_digest"),
                        **{k: predecessor[k] for k in ("series", "step") if predecessor and k in predecessor}},
        "collection": {"name": ex.collection.name, "exam_sha256": ex.collection.exam_sha256, "items": len(ex.collection.items),
                       "selection": ex.collection.selection, "sealed": ex.collection.sealed},
        "protocol": ex.terms, "serving_build": {"brain_sha256": ex.brain_digest}, "serving": serving,
        "valid": not invalid, "invalid_reasons": invalid, "completeness": completeness, "failures": failures,
        "items_right": None, "predecessor_items_right": None, "wins": None, "losses": None, "p_one_sided": None,
        "paired_gain": None, "alpha": ex.alpha, "step_holds": False, "kept_predecessor": kept,
        "exclusion": None, "overlap": counts, "integrity_flags": flags, "examined_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "burn": burned,
    }
    if grades is not None:
        later, earlier = grades
        everything = [i["id"] for i in ex.collection.items if i["id"] not in lost]
        full = _comparison(ex, later, earlier, everything)
        shown = full
        if excluded is not None:
            compared = [i for i in everything if i not in excluded]
            shown = _comparison(ex, later, earlier, compared)
            document["exclusion"] = {"enabled": True, "excluded": len(excluded), "compared": len(compared), "unexcluded": full}
        document.update(shown, step_holds=shown["wins"] > shown["losses"] and shown["p_one_sided"] < ex.alpha)
    return document
