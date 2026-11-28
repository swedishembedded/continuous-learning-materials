# shellcheck shell=bash
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Verifier library of a task's hidden tests/test.sh. It is shipped, with grade.py, in tests/materials/ of
# every task, so it reaches the verifier along with the tests and nothing else from the host is needed:
#
#     source "$(dirname "${BASH_SOURCE[0]}")/materials/verify.sh"
#     ...task checks, calling materials_fail "reason" on any failure...
#     materials_pass
#
# The task runs in the agent's own sandbox once the agent is done (Harbor's default), so the workspace
# already is what the agent left. Every graded exit path writes /logs/verifier/reward.txt (a number in
# [0, 1]; 1 is a pass) and report.json with a one-line reason. A verifier that grades several aspects
# records each as a metric (materials_metric NAME VALUE, then materials_finish REASON); the reward
# follows the task's scoring policy ($MATERIALS_SCORING: "all" = every metric full, or "functional" =
# functional_correctness alone), and verification.json keeps the verdict and metrics apart.

materials_logs="${MATERIALS_LOGS:-/logs}"
materials_repo="${MATERIALS_WORKSPACE:-/workspace/repo}"
materials_lib="$(dirname "${BASH_SOURCE[0]}")"
materials_scoring="${MATERIALS_SCORING:-all}"
materials_metrics=()

# materials_grade ARGS...: record the verdict through grade.py and end the script.
materials_grade() {
    local status=0
    python3 "${materials_lib}/grade.py" "${materials_logs}/verifier" "${materials_scoring}" "$@" || status=$?
    exit "${status}"
}

materials_fail() { materials_grade "$*" --reward 0 "${materials_metrics[@]}"; }
materials_pass() { materials_grade passed --reward 1; }

# materials_metric NAME VALUE: a graded aspect, VALUE in [0, 1].
materials_metric() { materials_metrics+=("$1=$2"); }

# materials_finish REASON: reward by the scoring policy from the metrics recorded.
materials_finish() {
    local reason="$1"
    materials_grade "${reason}" "${materials_metrics[@]}"
}

# materials_environment_error REASON: the trial could not be judged; no reward.
materials_environment_error() {
    printf 'environment_error: %s\n' "$*" >&2
    materials_grade "$*" --environment-error
}
