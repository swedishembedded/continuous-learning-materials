# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
"""``python -m materials.examination COMMAND``: the examiner (README, "The Lua environment and the examiner")."""

from __future__ import annotations

import sys
from pathlib import Path

from materials.errors import MaterialsError
from materials.examination.arguments import build_parser
from materials.examination.command import COMMANDS
from materials.jsonio import dumps_pretty

ROOT = Path(__file__).resolve().parents[2]


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        holds, summary = COMMANDS[args.command](args, ROOT)
    except MaterialsError as error:
        print(f"error: {error}", file=sys.stderr)
        return error.exit_code
    print(dumps_pretty(summary).decode())
    return 0 if holds else 1


if __name__ == "__main__":
    sys.exit(main())
