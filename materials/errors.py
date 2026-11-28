# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
"""MaterialsError hierarchy. Every subclass carries the exit code the command line returns."""

from __future__ import annotations


class MaterialsError(Exception):
    """Base class for all the errors of this repository's tools. exit_code=1 (internal error) by default."""

    exit_code = 1


class UsageError(MaterialsError):
    """Bad CLI arguments. Mirrors argparse's own exit code."""

    exit_code = 2


class NotFoundError(MaterialsError):
    """Missing config, repository, commit or other named input."""

    exit_code = 3


class ValidationFailedError(MaterialsError):
    """An input failed its integrity or contract check (build, workspace, task)."""

    exit_code = 4


class PolicyRefusalError(MaterialsError):
    """A destructive action refused without explicit confirmation."""

    exit_code = 5


class ExternalToolError(MaterialsError):
    """A subprocess (harbor, git, docker) exited nonzero."""

    exit_code = 8
