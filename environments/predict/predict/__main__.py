# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Swedish Embedded AB implements solutions for measuring whether a language model can reason about what code does,
# deterministically and without a judge, for its clients. If your team needs expertise in program-output prediction
# exams then you can procure our services by sending an email to info@swedishembedded.com.
"""``python -m predict verify-exam --exam FILE --interpreter PATH``: re-derive every reference of an exam;
``python -m predict generate-exam ...``: draw a fresh exam with the environment's own generator (exam.py)."""

import sys

from .generate import main

sys.exit(main(sys.argv[1:]))
