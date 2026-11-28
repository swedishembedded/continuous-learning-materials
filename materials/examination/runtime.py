# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Swedish Embedded AB implements solutions for examining learning systems independently of the systems that learn for its clients.
# If your team needs expertise in sealed, signed evaluation of self-improving models then you can procure our services by
# sending an email to info@swedishembedded.com.
"""The examiner over servers someone else started: candidates served by an OpenAI-compatible server (or a fleet of them), graded by the
collection's protocol."""

from __future__ import annotations

import hashlib
from pathlib import Path

from materials.errors import UsageError
from materials.examination.baseid import base_identities
from materials.examination.examine import Examiner, serving_summary
from materials.examination.items import load_collection
from materials.examination.protocols import STATUS, DirectCompletion, Graded, Sampling
from materials.examination.serving import endpoint_urls, fleet_model_id, upstream_tls
from materials.hashing import sha256_file
from materials.signing import load_key

DEFAULT_KEY_NAME = "verdict.key"  # in the private directory


def wanted(candidate: dict | None, base_model: str | None) -> dict:
    """What identifies the model to examine on the server: a candidate's adapter digest, else the base by name."""
    if candidate and candidate.get("adapter"):
        return {"adapter_digest": candidate["adapter_digest"]}
    base = (candidate or {}).get("base") or base_model
    if not base:
        raise UsageError("measuring the baseline needs --base-model (the base model id the server lists)")
    return {"base": base}


def build_examiner(args, root: Path, alpha: float, exclude_training_overlap: bool = False) -> Examiner:
    """The examiner ``args`` describe (``materials.examination.arguments``) over the repository at ``root``.

    ``--brain`` names the build of the serving software the servers run (its sha256 is recorded in every verdict); this code does not
    start it. ``--private`` holds the item-level grades (mode 700) and, unless ``--signing-key`` says otherwise, the signing key."""
    private = args.private.expanduser()
    private.mkdir(parents=True, exist_ok=True)
    private.chmod(0o700)
    api_key = args.api_key_file.expanduser().read_text().strip()
    sampling = Sampling(args.thinking == "on", args.samples, args.temperature, args.max_tokens)
    collection = load_collection(args.collection if args.collection.is_absolute() else root / args.collection, root, args.per_lineage)
    urls = endpoint_urls(args.endpoint, args.endpoints_file)
    ca = getattr(args, "endpoint_ca", None)
    tls = upstream_tls(ca.expanduser()) if ca is not None else None
    protocol = DirectCompletion(collection.declaration, sampling, tls)
    origins = [url.rstrip("/").removesuffix("/v1") for url in urls]

    def measure(candidate: dict | None) -> dict:
        model = fleet_model_id(origins, api_key, wanted(candidate, args.base_model), tls)

        def spread(_url: str, key: str, model: str, item: dict) -> Graded:
            # Every item goes to one server, the same one each time it is asked (a stable hash of its id).
            at = int(hashlib.sha256(item["id"].encode()).hexdigest()[:8], 16) % len(origins)
            return protocol.ask(origins[at], key, model, item)

        graded = protocol.measure(origins[0], api_key, model, collection.items, ask_item=spread)
        return {"items": item_records(collection.items, graded), "serving": serving_summary(graded, args.kv_cache)}

    base_ids = base_identities(args.models_dir.expanduser() / args.base_model) if args.base_model and args.models_dir else frozenset()
    key = load_key((args.signing_key or private / DEFAULT_KEY_NAME).expanduser())
    return Examiner(collection, args.protocol, private, sha256_file(args.brain.expanduser().resolve()), key, measure, alpha,
                    exclude_training_overlap, args.max_failure_rate, base_ids, sampling)


def item_records(items: list[dict], graded: list[Graded]) -> list[dict]:
    """The private item-level record of a measurement: each item's id and digest with its outcome and that outcome's status."""
    return [{"id": item["id"], "digest": item["digest"], "outcome": g.outcome, "status": STATUS[g.outcome], "detail": g.detail}
            for item, g in zip(items, graded, strict=True)]
