# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# The image of a vim task (environments/vim/harbor_task.py writes it into the task's environment/): Debian 13's Vim 9.1 and Python 3,
# installed from a fixed snapshot of the archive at pinned versions, the vim MCP server, the
# Sven configuration that makes its tools Sven's only tools, and the task's starting files.
FROM debian:trixie-slim@sha256:a72b4433de1cf7d6bae0c4cee74d0547f58601a643b3375f070c51600d63b6b2

# The snapshot keeps the pinned versions installable; apt verifies the archive's signatures.
RUN rm -f /etc/apt/sources.list.d/debian.sources \
    && printf '%s\n' \
        'deb [check-valid-until=no] http://snapshot.debian.org/archive/debian/20261120T000000Z trixie main' \
        'deb [check-valid-until=no] http://snapshot.debian.org/archive/debian-security/20261120T000000Z trixie-security main' \
        > /etc/apt/sources.list \
    && apt-get update \
    && apt-get install -y --no-install-recommends vim-nox=2:9.1.1230-2+deb13u2 python3=3.13.5-1 \
    && rm -rf /var/lib/apt/lists/*

COPY vim_mcp.py /opt/materials/vim/vim_mcp.py
COPY sven.yaml /etc/sven/config.yaml
COPY workspace/ /workspace/repo/
WORKDIR /workspace/repo
