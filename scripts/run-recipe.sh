#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Run one recipe of this repository with Splinter, from the repository's root: this script only configures the call
# (where the run and its state go, which model servers to use) and invokes `splinter`. It orchestrates nothing itself.
#
#   scripts/run-recipe.sh NAME RECIPE [PARENT]
#
# NAME      the run's name: its directory is runs/NAME (state in runs/.state/NAME)
# RECIPE    a recipe of this repository, e.g. recipes/vim-manual/transfer.yaml
# PARENT    the name of an earlier run to fork: its stages the recipe leaves unchanged are reused, not recomputed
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
set -euo pipefail

if [ $# -lt 2 ]; then
    sed -n '/^# Run one recipe/,/^set -euo/p' "$0" | sed '$d; s/^# \{0,1\}//' >&2
    exit 2
fi
name=$1 recipe=$2 parent=${3:-}
runs=${RUNS:-runs}
key_file=${BRAIN_KEY_FILE:-brain.key}
chat_url=${BRAIN_CHAT_URL:-http://127.0.0.1:8990/v1}
train_url=${BRAIN_TRAIN_URL:-$chat_url}
artifacts=${BRAIN_ARTIFACTS:-brain-store/artifacts}
adapters=${BRAIN_ADAPTERS:-brain-store/adapters}

# The connection the recipes call `brain`, for this machine.
machine=$(mktemp)
trap 'rm -f "$machine"' EXIT
printf 'connections:\n  brain: { protocol: openai, url: "%s", token: "env:SPLINTER_BRAIN_KEY" }\n' "$chat_url" > "$machine"

verb=(run "$recipe")
[ -z "$parent" ] || verb=(fork "$runs/$parent" --recipe "$recipe")
SPLINTER_BRAIN_KEY=$(cat "$key_file") exec splinter "${verb[@]}" \
    --out "$runs/$name" --state "$runs/.state/$name" --config "$machine" \
    --brain-endpoint "$train_url" ${BRAIN_CA_FILE:+--brain-ca-file "$BRAIN_CA_FILE"} \
    --brain-key-file "$key_file" --brain-artifact-store "$artifacts" \
    --brain-adapter-dir "$adapters" --cluster off --job-launcher local
