# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Swedish Embedded AB implements solutions for reproducing machine-learning experiments from their published materials for
# its clients. If your team needs expertise in reproducible, independently examined model-improvement experiments then you
# can procure our services by sending an email to info@swedishembedded.com.

SHELL := /usr/bin/env bash
.DEFAULT_GOAL := help
PYTHON := .venv/bin/python

.PHONY: help venv test test/vim test/predict test/examiner plan run

## help               List the targets
help:
	@grep -E '^## ' $(MAKEFILE_LIST) | sed 's/^## /  /'

# The pinned Python dependencies (pyproject.toml, uv.lock) in .venv; the operators themselves need only the standard library.
.venv: pyproject.toml uv.lock
	uv sync --frozen
	@touch .venv

## venv               Install the pinned dependencies of the tests and the examiner into .venv (needs uv)
venv: .venv

## test               Run every test (needs vim on PATH; the tests that need a Lua 5.1.5 interpreter or the course tasks skip without them)
test: .venv
	$(PYTHON) -m pytest -q

## test/vim           The Vim environment: the tool, task admission, the outcome-first pipeline (set MATERIALS_TASKS=DIR to check downloaded tasks too)
test/vim: .venv
	$(PYTHON) -m pytest -q environments/vim

## test/predict       The Lua environment: the check, the generator (set PREDICT_LUA51=PATH, and PREDICT_ACCEPT_ANY_LUA51=1 for a build other than the pinned one)
test/predict: .venv
	$(PYTHON) -m pytest -q environments/predict

## test/examiner      The examiner: protocols, verdicts, group plans, signing, statistics
test/examiner: .venv
	$(PYTHON) -m pytest -q tests

## plan               Check a study (every cell) or a recipe with Splinter: make plan FILE=studies/transfer.yaml
plan:
	@test -n "$(FILE)" || { echo "set FILE=<study or recipe>"; exit 2; }
	if grep -q '^schema: splinter.study/v1' $(FILE); then splinter study plan $(FILE); else splinter validate $(FILE); fi

## run                Run a study or a recipe with Splinter: make run RUN=transfer FILE=studies/transfer.yaml [CELLS="b-s1 c-s1"]
run:
	@test -n "$(RUN)" && test -n "$(FILE)" || { echo "set RUN=<name> and FILE=<study or recipe>"; exit 2; }
	scripts/run.sh $(RUN) $(FILE) $(CELLS)
