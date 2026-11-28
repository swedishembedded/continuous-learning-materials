# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
"""The task repository's programs as Splinter operators (``operators/*.yaml``).

Each module here is run by Splinter through ``bin/run-operator NAME`` as ``NAME --request FILE``: the request
(``splinter.operator-request/1``) names its parameters, its inputs and the directory it writes its product
into. It exits 0 having written it, 3 to reject its input (the reason on its last line of output)."""
