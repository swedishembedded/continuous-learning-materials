# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Swedish Embedded AB implements solutions for deciding whether one way of training models beats another across seeds, not only one
# adapter against another, for its clients. If your team needs expertise in lineage-level, cluster-aware model comparisons then you
# can procure our services by sending an email to info@swedishembedded.com.
"""Group comparisons (README, "The Lua environment and the examiner"): the mean share of items right of one group of candidates
(say four lineages of one training design) against another's, judged by a plan the consumer supplies as data.

    name = "lineage-level"
    level = 0.95               # the two-sided level of both intervals
    margin = 0.02              # the equivalence margin, in share of the compared items
    bootstrap = 10000          # replicates; each resamples families (with replacement) and, within each group, candidates, jointly
    bootstrap_seed = 1         # the replicates are reproducible
    exclude_training_overlap = true  # optional (default true): an item matching any material of either group's candidates is not compared
    similarity = false         # optional: report the distribution of each item's nearest training program (token-set Jaccard)
    [strata]                   # optional: the comparison again within strata of the compared items
    baseline = true            # items the baseline answers right / wrong
    families = {seen = ["..."]}  # named sets of families; the families in none of them are "rest"
    family_sets = true         # one stratum per ``family_set`` an exam item carries (a generated exam marks its families: v1 old, v2 never examined)
    [groups.treatment]
    candidates = ["<series>/<step>/candidate.json", ...]   # a candidate's material: its training-tasks.jsonl and those of earlier steps
    [groups.base]
    baseline = true            # the base model as it is
    [[comparisons]]
    name = "primary"
    treatment = "treatment"
    control = "base"

A comparison's outcome is ``treatment_better`` (the bootstrap interval's lower bound above 0), ``control_better`` (its upper bound below 0),
``equivalent`` (the interval within plus or minus the margin), else ``inconclusive``, in that order. Beside it the family-clustered
interval of the per-item difference of the group means (``materials.stats.clustered_mean``). The verdict is signed and holds aggregates
only (no item or family names); per-family right counts go to ``<private>/reports/<plan name>.json``."""

from __future__ import annotations

import math
import random
import tomllib
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from materials.errors import UsageError
from materials.examination import overlap
from materials.examination.candidates import TRAINING_MATERIAL
from materials.examination.examine import Examiner, audit_measurement, audit_serving, grades_of, load_candidate
from materials.examination.protocols import RIGHT
from materials.jsonio import atomic_write_bytes, dumps_pretty
from materials.signing import sign
from materials.stats import clustered_mean

SCHEMA = "materials.examination.groups/1"
OUTCOMES = ("treatment_better", "control_better", "equivalent", "inconclusive")
SIMILARITY_THRESHOLDS = (0.5, 0.7, 0.9, 1.0)


@dataclass(frozen=True)
class Group:
    candidates: tuple[Path, ...] = ()
    baseline: bool = False


WEIGHTS = ("item", "family_set")


@dataclass(frozen=True)
class GroupPlan:
    name: str
    groups: dict[str, Group]
    comparisons: tuple[tuple[str, str, str], ...]  # (name, treatment, control)
    level: float = 0.95
    margin: float = 0.02
    bootstrap: int = 10000
    bootstrap_seed: int = 1
    exclude_training_overlap: bool = True
    similarity: bool = False
    strata_baseline: bool = False
    strata_families: dict[str, frozenset[str]] = field(default_factory=dict)
    strata_family_sets: bool = False
    weight: str = "item"  # WEIGHTS: how the items of a comparison are averaged into one share

    def describe(self) -> str:
        if self.weight == "family_set":
            how = (f"difference of the groups' mean share right, each family_set (language) weighted equally whatever its item count; "
                   f"{self.level:.0%} interval from {self.bootstrap} bootstrap replicates resampling families within each family_set and "
                   f"candidates within each group jointly, then averaging the per-family_set shares")
        else:
            how = (f"difference of the groups' mean share right; {self.level:.0%} interval from {self.bootstrap} bootstrap replicates resampling families "
                   f"and candidates within each group jointly")
        return (how + f"; treatment_better when its lower bound is above 0, control_better when its upper bound "
                f"is below 0, equivalent when it lies within +-{self.margin}, else inconclusive"
                + ("; over the items no candidate of either group trained on" if self.exclude_training_overlap else ""))


def load_group_plan(path: Path) -> GroupPlan:
    try:
        data = tomllib.loads(path.read_text())
    except (OSError, ValueError) as exc:
        raise UsageError(f"{path}: not a group plan ({exc})") from None
    known = {"name", "level", "margin", "bootstrap", "bootstrap_seed", "exclude_training_overlap", "similarity", "strata", "groups", "comparisons", "weight"}
    if unknown := sorted(set(data) - known):
        raise UsageError(f"{path}: unknown group plan keys {unknown}")
    try:
        built = {name: Group(tuple(Path(p).expanduser() for p in g.get("candidates", [])), bool(g.get("baseline", False)))
                 for name, g in data["groups"].items()}
        comparisons = tuple((str(c["name"]), str(c["treatment"]), str(c["control"])) for c in data["comparisons"])
        strata = data.get("strata", {})
        plan = GroupPlan(str(data["name"]), built, comparisons, float(data.get("level", 0.95)), float(data["margin"]),
                         int(data.get("bootstrap", 10000)), int(data.get("bootstrap_seed", 1)), bool(data.get("exclude_training_overlap", True)),
                         bool(data.get("similarity", False)), bool(strata.get("baseline", False)),
                         {str(k): frozenset(v) for k, v in strata.get("families", {}).items()}, bool(strata.get("family_sets", False)),
                         str(data.get("weight", "item")))
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise UsageError(f"{path}: a group plan sets name, margin, [groups.<name>] and [[comparisons]] ({exc})") from None
    if plan.weight not in WEIGHTS:
        raise UsageError(f"{path}: weight is one of {list(WEIGHTS)}")
    if not 0 < plan.level < 1 or plan.margin < 0 or plan.bootstrap < 100:
        raise UsageError(f"{path}: level is in (0, 1), margin at least 0, bootstrap at least 100")
    for name, group in plan.groups.items():
        if group.baseline == bool(group.candidates):
            raise UsageError(f"{path}: group {name} is either the baseline or a list of candidates")
    names = [c[0] for c in plan.comparisons]
    if len(set(names)) != len(names) or any(side not in plan.groups for c in plan.comparisons for side in c[1:]):
        raise UsageError(f"{path}: comparisons have distinct names and compare defined groups")
    named = [f for chosen in plan.strata_families.values() for f in chosen]
    if "rest" in plan.strata_families or len(named) != len(set(named)):
        raise UsageError(f"{path}: family strata are disjoint and none is called rest")
    return plan


def material_of(candidate_file: Path) -> list[Path]:
    """What a candidate in an inbox trained on: its own step's material and that of every earlier step of its series."""
    candidate = load_candidate(candidate_file)
    directory = candidate_file.parent
    step = candidate.get("step")
    earlier = [directory.parent / str(n) / TRAINING_MATERIAL for n in range(1, step)] if isinstance(step, int) else []
    return [directory / TRAINING_MATERIAL, *earlier]


def _quantile(sorted_values: list[float], q: float) -> float:
    return sorted_values[min(len(sorted_values) - 1, max(0, math.ceil(q * len(sorted_values)) - 1))]


def difference(treatment: list[dict[str, bool]], control: list[dict[str, bool]], ids: list[str], families: dict[str, str], level: float,
               margin: float, replicates: int, seed: int | str, marks: dict[str, str] | None = None) -> dict:
    """The treatment group's mean share right over ``ids`` less the control group's, with its bootstrap and family-clustered intervals.
    With ``marks`` (item id to family_set) the share is the equally weighted mean of the per-family_set shares instead of the mean over items."""
    if not ids:
        return {"items": 0, "families": 0, "difference": None, "interval": None, "outcome": "inconclusive", "clustered": None}
    if marks is not None:
        return _weighted_difference(treatment, control, ids, families, marks, level, margin, replicates, seed)
    names = sorted({families[i] for i in ids})
    index = {f: k for k, f in enumerate(names)}
    sizes = [0] * len(names)
    for i in ids:
        sizes[index[families[i]]] += 1

    def per_family(grades: dict[str, bool]) -> list[int]:
        counts = [0] * len(names)
        for i in ids:
            counts[index[families[i]]] += grades[i]
        return counts

    t_counts, c_counts = [per_family(g) for g in treatment], [per_family(g) for g in control]
    n = len(ids)
    t_share = sum(sum(c) for c in t_counts) / n / len(t_counts)
    c_share = sum(sum(c) for c in c_counts) / n / len(c_counts)
    rng = random.Random(f"{seed}")
    draws = []
    for _ in range(replicates):
        weights = [0] * len(names)
        for _ in names:
            weights[rng.randrange(len(names))] += 1
        total = sum(w * s for w, s in zip(weights, sizes, strict=True))
        if not total:
            continue

        def mean_share(counts: list[list[int]]) -> float:
            picked = [counts[rng.randrange(len(counts))] for _ in counts]
            return sum(sum(w * c for w, c in zip(weights, row, strict=True)) for row in picked) / total / len(picked)

        draws.append(mean_share(t_counts) - mean_share(c_counts))
    draws.sort()
    low, high = _quantile(draws, (1 - level) / 2), _quantile(draws, (1 + level) / 2)
    if low > 0:
        outcome = "treatment_better"
    elif high < 0:
        outcome = "control_better"
    elif -margin <= low and high <= margin:
        outcome = "equivalent"
    else:
        outcome = "inconclusive"
    per_item = [sum(g[i] for g in treatment) / len(treatment) - sum(g[i] for g in control) / len(control) for i in ids]
    clustered = clustered_mean(per_item, [families[i] for i in ids], level)
    return {"items": n, "families": len(names), "treatment_share": t_share, "control_share": c_share, "difference": t_share - c_share,
            "interval": [low, high], "outcome": outcome,
            "clustered": {"mean": clustered.mean, "interval": None if clustered.interval is None else list(clustered.interval),
                          "standard_error": clustered.standard_error, "families": clustered.clusters}}


def _outcome(low: float, high: float, margin: float) -> str:
    if low > 0:
        return "treatment_better"
    if high < 0:
        return "control_better"
    return "equivalent" if -margin <= low and high <= margin else "inconclusive"


def _weighted_difference(treatment: list[dict[str, bool]], control: list[dict[str, bool]], ids: list[str], families: dict[str, str],
                         marks: dict[str, str], level: float, margin: float, replicates: int, seed: int | str) -> dict:
    """``difference`` with every family_set weighted equally: a group's share is the mean over the family_sets of its share of the family_set's
    items. A replicate resamples the families of each family_set with replacement and the candidates of each group (one draw per group, shared by
    the family_sets), then averages the per-family_set shares. The family-clustered interval is not defined for this weighting and is omitted."""
    sets = sorted({marks[i] for i in ids})
    names = {m: sorted({families[i] for i in ids if marks[i] == m}) for m in sets}
    index = {m: {f: k for k, f in enumerate(names[m])} for m in sets}
    sizes = {m: [0] * len(names[m]) for m in sets}
    for i in ids:
        sizes[marks[i]][index[marks[i]][families[i]]] += 1

    def per_family(grades: dict[str, bool]) -> dict[str, list[int]]:
        counts = {m: [0] * len(names[m]) for m in sets}
        for i in ids:
            counts[marks[i]][index[marks[i]][families[i]]] += grades[i]
        return counts

    t_counts, c_counts = [per_family(g) for g in treatment], [per_family(g) for g in control]

    def share(candidates: list[dict[str, list[int]]], weights: dict[str, list[int]]) -> float:
        total = 0.0
        for m in sets:
            denominator = sum(w * n for w, n in zip(weights[m], sizes[m], strict=True))
            total += sum(sum(w * c for w, c in zip(weights[m], row[m], strict=True)) for row in candidates) / denominator / len(candidates)
        return total / len(sets)

    whole = {m: [1] * len(names[m]) for m in sets}
    t_share, c_share = share(t_counts, whole), share(c_counts, whole)
    rng = random.Random(f"{seed}")
    draws = []
    for _ in range(replicates):
        weights = {m: [0] * len(names[m]) for m in sets}
        for m in sets:
            for _ in names[m]:
                weights[m][rng.randrange(len(names[m]))] += 1
        if not all(sum(w * n for w, n in zip(weights[m], sizes[m], strict=True)) for m in sets):
            continue
        t_pick = [t_counts[rng.randrange(len(t_counts))] for _ in t_counts]
        c_pick = [c_counts[rng.randrange(len(c_counts))] for _ in c_counts]
        draws.append(share(t_pick, weights) - share(c_pick, weights))
    draws.sort()
    low, high = _quantile(draws, (1 - level) / 2), _quantile(draws, (1 + level) / 2)
    return {"items": len(ids), "families": sum(len(v) for v in names.values()), "family_sets": len(sets), "weight": "family_set",
            "treatment_share": t_share, "control_share": c_share, "difference": t_share - c_share, "interval": [low, high],
            "outcome": _outcome(low, high, margin), "clustered": None,
            "clustered_omitted": "the family-clustered interval weights items, not family_sets"}


def _similarity(materials: list[Path], ex: Examiner) -> dict:
    comments = ex.collection.comment_pattern
    values = sorted(v for v in overlap.nearest_similarity(materials, ex.collection.items, comments) if v is not None)
    if not values:
        return {"items": 0}
    return {"items": len(values), "measure": "token-set Jaccard of the item's program to its nearest training program (comments removed)",
            "material_files": len(materials), "min": values[0], "max": values[-1], "mean": sum(values) / len(values),
            "quantiles": {str(q): _quantile(values, q) for q in (0.1, 0.25, 0.5, 0.75, 0.9, 0.99)},
            "at_least": {str(t): sum(v >= t for v in values) for t in SIMILARITY_THRESHOLDS}}


def compare(ex: Examiner, plan: GroupPlan) -> dict:
    """The signed group verdict of ``plan`` (each candidate measured once, stored grades reused) and the private per-family report."""
    members: dict[str, list[tuple[str, dict | None, list[Path]]]] = {}
    for name, group in plan.groups.items():
        if group.baseline:
            members[name] = [("base", None, [])]
        else:
            members[name] = [(str(path), load_candidate(path), material_of(path)) for path in group.candidates]
    records: dict[str, dict] = {}
    reasons: list[str] = []
    lost: set[str] = set()
    for rows in members.values():
        for key, candidate, _ in rows:
            if key in records:
                continue
            record = grades_of(ex, candidate)
            records[key] = record
            label = key if candidate is None else f"{candidate.get('series')}-{candidate.get('step')}"
            _, why, gone = audit_measurement(ex, record, label)
            reasons += why + audit_serving(candidate, record, label, (candidate or {}).get("base_digest"), ex.base_ids)
            if gone and len(gone) / len(ex.collection.items) > ex.max_failure_rate:
                reasons.append(f"{label}: {len(gone)} items failed, above the tolerated {ex.max_failure_rate:.1%}")
            lost |= gone
    document = {"schema": SCHEMA, "plan": plan.name, "rule": plan.describe(), "valid": not reasons, "invalid_reasons": reasons,
                "collection": {"name": ex.collection.name, "exam_sha256": ex.collection.exam_sha256, "items": len(ex.collection.items)},
                "protocol": ex.terms, "serving_build": {"brain_sha256": ex.brain_digest},
                "level": plan.level, "margin": plan.margin, "bootstrap": {"replicates": plan.bootstrap, "seed": plan.bootstrap_seed,
                "resamples": "families with replacement and, within each group, candidates with replacement, jointly"},
                "groups": {}, "comparisons": {}, "similarity": None, "examined_at": datetime.now(UTC).isoformat(timespec="seconds")}
    if reasons:
        return sign(document, ex.key)
    grades = {key: {r["id"]: r["outcome"] == RIGHT for r in record["items"]} for key, record in records.items()}
    families = {i["id"]: str(i.get("family", i["id"])) for i in ex.collection.items}
    marks = {i["id"]: str(i.get("family_set", "unmarked")) for i in ex.collection.items}
    everything = [i["id"] for i in ex.collection.items if i["id"] not in lost]
    comments = ex.collection.comment_pattern
    for name, rows in members.items():
        shares = [sum(grades[k][i] for i in everything) / len(everything) for k, _, _ in rows]
        document["groups"][name] = {"candidates": len(rows), "members": [k if c is None else f"{c.get('series')}/{c.get('step')}" for k, c, _ in rows],
                                    "share": sum(shares) / len(shares), "shares": shares}
    baseline = grades_of(ex, None) if plan.strata_baseline else None
    base_right = {r["id"] for r in baseline["items"] if r["outcome"] == RIGHT} if baseline else set()
    for name, treatment, control in plan.comparisons:
        materials = [p for side in (treatment, control) for _, _, ms in members[side] for p in ms]
        present = [p for p in dict.fromkeys(materials) if p.is_file()]
        excluded = (overlap.matching_ids(present, ex.collection.items, comments)
                    if plan.exclude_training_overlap else set())
        ids = [i for i in everything if i not in excluded]
        t_grades, c_grades = [grades[k] for k, _, _ in members[treatment]], [grades[k] for k, _, _ in members[control]]
        result = difference(t_grades, c_grades, ids, families, plan.level, plan.margin, plan.bootstrap, f"{plan.bootstrap_seed}/{name}",
                            marks if plan.weight == "family_set" else None)
        strata: dict[str, dict] = {}
        if plan.strata_baseline:
            strata["baseline_right"] = [i for i in ids if i in base_right]
            strata["baseline_wrong"] = [i for i in ids if i not in base_right]
        if plan.strata_families:
            for label, chosen in plan.strata_families.items():
                strata[label] = [i for i in ids if families[i] in chosen]
            listed = set().union(*plan.strata_families.values())
            strata["rest"] = [i for i in ids if families[i] not in listed]
        if plan.strata_family_sets:
            for marked in sorted({marks[i] for i in ids}):
                strata[f"family_set:{marked}"] = [i for i in ids if marks[i] == marked]
        result["strata"] = {label: difference(t_grades, c_grades, chosen, families, plan.level, plan.margin, plan.bootstrap,
                                               f"{plan.bootstrap_seed}/{name}/{label}") for label, chosen in strata.items()}
        document["comparisons"][name] = {"treatment": treatment, "control": control, "excluded": len(excluded), "compared": len(ids),
                                         "incomplete_material": len(present) != len(dict.fromkeys(materials)), **result}
    if plan.similarity:
        everything_trained = [p for rows in members.values() for _, _, ms in rows for p in ms if p.is_file()]
        document["similarity"] = _similarity(list(dict.fromkeys(everything_trained)), ex)
    _report(ex, plan, members, grades, families, everything)
    return sign(document, ex.key)


def _report(ex: Examiner, plan: GroupPlan, members: dict, grades: dict, families: dict[str, str], ids: list[str]) -> None:
    """Per family, its items and each group's right answers summed over the group's candidates: private, mode 600."""
    report: dict[str, dict] = {}
    for i in ids:
        row = report.setdefault(families[i], {"items": 0, **{g: {"right": 0, "candidates": len(rows)} for g, rows in members.items()}})
        row["items"] += 1
        for g, rows in members.items():
            row[g]["right"] += sum(grades[k][i] for k, _, _ in rows)
    path = ex.private / "reports" / f"{plan.name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(path, dumps_pretty({"plan": plan.name, "exam_sha256": ex.collection.exam_sha256, "families": dict(sorted(report.items()))}))
    path.chmod(0o600)
