#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Run a study or a recipe of this repository with Splinter, from the repository's root: this script only configures the
# call (where the runs and their state go, which model servers to use) and invokes `splinter`. It orchestrates nothing.
#
#   scripts/run.sh NAME FILE [CELL...]
#
# NAME      the run's name: its directory is runs/NAME (state in runs/.state/NAME); a study's cells are runs/NAME/CELL
# FILE      a study (studies/transfer.yaml) or a recipe (recipes/vim-manual/loop.yaml)
# CELL      a study's cells to run (default: every cell, in the study's order)
#
# The servers are the ones the paper's appendix starts; point the script at yours with these variables (the defaults are a
# single local server on one port):
#   BRAIN_KEY_FILE      the file holding the servers' API key (default: brain.key)
#   BRAIN_CHAT_URL      the OpenAI-compatible server (or router) attempts and evaluations use (default: http://127.0.0.1:8990/v1)
#   BRAIN_TRAIN_URL     the server a training job goes to (default: the same as BRAIN_CHAT_URL)
#   BRAIN_CA_FILE       a PEM file of certificate authorities the servers' https:// certificates may chain to (optional)
#   BRAIN_ARTIFACTS     the store trained models are written to (default: brain-store/artifacts)
#   BRAIN_ADAPTERS      the directory the servers load adapters from (default: brain-store/adapters)
#   RUNS                where runs go (default: runs)
#   AGENT_CONCURRENCY   model calls an authoring stage makes at once (default: 240)
#   ATTEMPT_CONCURRENCY attempts an attempt stage runs at once (default: 384)
set -euo pipefail

if [ $# -lt 2 ]; then
    sed -n '/^# Run a study/,/^set -euo/p' "$0" | sed '$d; s/^# \{0,1\}//' >&2
    exit 2
fi
name=$1 file=$2
shift 2
runs=${RUNS:-runs}
key_file=${BRAIN_KEY_FILE:-brain.key}
chat_url=${BRAIN_CHAT_URL:-http://127.0.0.1:8990/v1}
train_url=${BRAIN_TRAIN_URL:-$chat_url}
artifacts=${BRAIN_ARTIFACTS:-brain-store/artifacts}
adapters=${BRAIN_ADAPTERS:-brain-store/adapters}

# This machine: the connection the recipes call `brain`, and how many authoring calls and attempts run at once (the
# paper's servers took 240 and 384; scheduling, which no product depends on).
machine=$(mktemp)
trap 'rm -f "$machine"' EXIT
printf 'connections:\n  brain: { protocol: openai, url: "%s", token: "env:SPLINTER_BRAIN_KEY" }\n' "$chat_url" > "$machine"
printf 'execution:\n  concurrency: { agent: %s, attempt.collect: %s }\n' "${AGENT_CONCURRENCY:-240}" "${ATTEMPT_CONCURRENCY:-384}" >> "$machine"

if grep -q '^schema: splinter.study/v1' "$file"; then
    verb=(study run "$file")
    for cell in "$@"; do verb+=(--cell "$cell"); done
else
    verb=(run "$file")
fi
SPLINTER_BRAIN_KEY=$(cat "$key_file") exec splinter "${verb[@]}" \
    --out "$runs/$name" --state "$runs/.state/$name" --config "$machine" \
    --brain-endpoint "$train_url" ${BRAIN_CA_FILE:+--brain-ca-file "$BRAIN_CA_FILE"} \
    --brain-key-file "$key_file" --brain-artifact-store "$artifacts" \
    --brain-adapter-dir "$adapters" --cluster off --job-launcher local
