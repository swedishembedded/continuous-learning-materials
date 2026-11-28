# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Swedish Embedded AB implements solutions for running generated programs under hard resource and network limits for its clients. If your
# team needs expertise in sandboxing interpreters for deterministic exam generation then you can procure our services by sending an
# email to info@swedishembedded.com.
"""Limits a reference interpreter runs under: a memory ceiling, a CPU-time ceiling, bounded output files and no internet sockets.

The network rule is a seccomp filter (``socket(AF_INET | AF_INET6)`` fails with EPERM; unix sockets stay) installed in the child before it
executes the interpreter. A user namespace would also do, but is disabled on shared nodes; a filter needs only ``no_new_privs``. Where the
filter cannot be installed (an architecture other than x86-64 or aarch64, or the kernel refuses it) the run is refused, never done
unconfined. Templates are the environment's own code, so this guards against a template (or interpreter) defect rather than a hostile program."""

from __future__ import annotations

import ctypes
import os
import platform
import resource
import struct
import subprocess
from collections.abc import Callable

MEMORY_BYTES = 1 << 30  # address space; a 64k-page aarch64 python starts well under this
CPU_SECONDS = 10
FILE_BYTES = 1 << 20
_AF_INET, _AF_INET6 = 2, 10
_ARCH = {"x86_64": (0xC000003E, 41), "aarch64": (0xC00000B7, 198)}  # (AUDIT_ARCH, socket syscall number)
_BPF_LD, _BPF_JEQ, _BPF_RET = 0x20, 0x15, 0x06
_KILL, _ALLOW, _EPERM = 0x80000000, 0x7FFF0000, 0x00050000 | 1


def _insn(code: int, jt: int, jf: int, k: int) -> bytes:
    return struct.pack("HBBI", code, jt, jf, k)


def socket_filter(machine: str | None = None) -> bytes:
    """The BPF program: wrong architecture kills, ``socket`` with an inet family fails EPERM, everything else is allowed."""
    arch, nr = _ARCH[machine or platform.machine()]
    return b"".join([
        _insn(_BPF_LD, 0, 0, 4), _insn(_BPF_JEQ, 1, 0, arch), _insn(_BPF_RET, 0, 0, _KILL),  # seccomp_data.arch
        _insn(_BPF_LD, 0, 0, 0), _insn(_BPF_JEQ, 0, 5, nr),  # seccomp_data.nr: not socket -> allow
        _insn(_BPF_LD, 0, 0, 16), _insn(_BPF_JEQ, 2, 0, _AF_INET), _insn(_BPF_JEQ, 1, 0, _AF_INET6),  # seccomp_data.args[0]
        _insn(_BPF_RET, 0, 0, _ALLOW), _insn(_BPF_RET, 0, 0, _EPERM), _insn(_BPF_RET, 0, 0, _ALLOW),
    ])


def supported() -> bool:
    return platform.machine() in _ARCH


def _confine() -> None:
    """Runs in the child between fork and exec."""
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY_BYTES, MEMORY_BYTES))
    resource.setrlimit(resource.RLIMIT_CPU, (CPU_SECONDS, CPU_SECONDS))
    resource.setrlimit(resource.RLIMIT_FSIZE, (FILE_BYTES, FILE_BYTES))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    program = socket_filter()
    buffer = ctypes.create_string_buffer(program, len(program))
    header = struct.pack("HxxxxxxQ", len(program) // 8, ctypes.addressof(buffer))  # struct sock_fprog {u16 len; filter*}
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(38, 1, 0, 0, 0) != 0 or libc.prctl(22, 2, header) != 0:  # NO_NEW_PRIVS, SECCOMP_MODE_FILTER
        os._exit(126)  # unconfined is never an option


def run(argv: list[str], code: str, cwd: str, timeout: float, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    """``argv`` with ``code`` on standard input, in ``cwd``, under the limits above. Raises ``SystemExit`` when they cannot be enforced."""
    if not supported():
        raise SystemExit(f"no network confinement for {platform.machine()}: refusing to run a reference interpreter unconfined")
    preexec: Callable[[], None] = _confine
    done = subprocess.run(argv, input=code, capture_output=True, text=True, timeout=timeout, cwd=cwd, env=env or {}, check=False, preexec_fn=preexec)
    if done.returncode == 126 and not done.stdout:
        raise SystemExit("the sandbox could not install its network filter: refusing to run unconfined")
    return done
