# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Swedish Embedded AB implements solutions for examining learning systems independently of the systems that learn for its clients.
# If your team needs expertise in sealed, signed evaluation of self-improving models then you can procure our services by
# sending an email to info@swedishembedded.com.
"""Finding the model to examine on servers someone else started: the endpoints list their models, and exactly one of them must be the
candidate (its adapter by digest) or the base (by id). Nothing is started here."""

from __future__ import annotations

import json
import ssl
import urllib.request
from pathlib import Path

from materials.errors import ExternalToolError, UsageError


def upstream_tls(ca_file: Path | None) -> ssl.SSLContext:
    """How an endpoint's certificate is verified: against the system's roots and, when ``ca_file`` names one, the authorities
    in it as well. Verification is never turned off; a CA file only adds what may be trusted."""
    context = ssl.create_default_context()
    if ca_file is not None:
        try:
            context.load_verify_locations(cafile=str(ca_file))
        except (OSError, ssl.SSLError) as exc:
            raise UsageError(f"endpoint CA file {ca_file}: {exc}") from None
    return context


def read_endpoints_file(path: Path) -> list[str]:
    """The URLs of an endpoints file, one a line (blank lines and ``#`` comments ignored)."""
    try:
        lines = path.read_text().splitlines()
    except OSError as exc:
        raise UsageError(f"{path}: {exc}") from None
    return [line.strip() for line in lines if line.strip() and not line.strip().startswith("#")]


def endpoint_urls(endpoints: list[str], endpoints_file: Path | None) -> list[str]:
    """The servers named by ``--endpoint`` (repeatable) and ``--endpoints-file``, in that order, each an http(s) URL named once."""
    urls = list(endpoints) + (read_endpoints_file(endpoints_file) if endpoints_file is not None else [])
    if not urls:
        raise UsageError("name the servers to examine on: --endpoint URL (repeatable) or --endpoints-file FILE")
    for url in urls:
        if not url.startswith(("http://", "https://")):
            raise UsageError(f"--endpoint {url!r} must be an http(s) URL")
    if len(set(urls)) != len(urls):
        raise UsageError(f"--endpoint lists {', '.join(sorted({u for u in urls if urls.count(u) > 1}))} twice")
    return urls


def fleet_model_id(origins: list[str], key: str, wanted: dict, tls: ssl.SSLContext | None) -> str:
    """The model to ask for on the servers: every one of them (``origins``: each server's ``scheme://host:port``) must list exactly the
    model ``wanted`` names (the candidate's adapter by its digest, or the base) under one id, before anything is asked; a server that
    lists another, none or a different id is refused by URL. Every reply is checked against the candidate again afterwards
    (``examine.audit_serving``)."""
    ids = {}
    for url in origins:
        request = urllib.request.Request(f"{url}/v1/models", headers={"Authorization": "Bearer " + key})
        try:
            listed = json.loads(urllib.request.urlopen(request, timeout=60, context=tls).read())["data"]
        except (OSError, ValueError, KeyError) as exc:
            raise ExternalToolError(f"the endpoint {url} does not list its models: {exc}") from None
        try:
            ids[url] = model_id(listed, wanted)
        except UsageError as exc:
            raise UsageError(f"the endpoint {url} does not serve the model under examination: {exc}") from None
    if len(set(ids.values())) != 1:
        raise UsageError(f"the endpoints serve the model under examination under different ids: {ids}")
    return next(iter(ids.values()))


def model_id(models: list[dict], wanted: dict) -> str:
    """The served model to ask for: the one whose adapter has the candidate's digest, or the base by its id. Exactly one
    must match; anything else is refused rather than guessed."""
    if wanted.get("adapter_digest"):
        digest = wanted["adapter_digest"]
        digest = digest if digest.startswith("sha256:") else "sha256:" + digest
        matches = [m["id"] for m in models if (m.get("adapter") or {}).get("digest") == digest]
    elif wanted.get("base"):
        matches = [m["id"] for m in models if m["id"] == wanted["base"] and not m.get("adapter")]
    else:
        raise UsageError("a candidate names neither its adapter digest nor its base model")
    if len(matches) != 1:
        raise UsageError(f"the server lists {len(matches)} models matching {wanted}: {[m['id'] for m in models]}")
    return matches[0]
