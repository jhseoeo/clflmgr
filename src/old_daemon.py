"""Stops the background process that versions up to 0.3.1 left running.

Those versions started one daemon per project and never stopped it. This module
and its call in init.py can be removed once nobody updates from them any more.
"""

from __future__ import annotations

import hashlib
import json
import os
import signal
import socket
import struct
import subprocess
import sys


def stop_old_daemon(project_dir: str) -> bool:
    """Stop the project's old daemon, if there is one. True if it was stopped."""
    digest = hashlib.sha256(project_dir.encode()).hexdigest()[:12]
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
            conn.settimeout(1)
            conn.connect(f"/tmp/clflmgr/{digest}/clflmgr.sock")
            # Ask the system who is answering. The PID file may be out of date,
            # and its number may belong to another process by now.
            pid = _peer_pid(conn)
            conn.sendall(b'{"action": "ping"}\n')
            if json.loads(conn.recv(4096)) != {"ok": True}:
                return False
        if pid <= 1 or not _is_daemon(pid):
            return False
        os.kill(pid, signal.SIGTERM)  # it removes its own socket and PID file
        return True
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


def _peer_pid(conn: socket.socket) -> int:
    if sys.platform == "darwin":
        return conn.getsockopt(0, 2)  # SOL_LOCAL, LOCAL_PEERPID
    if hasattr(socket, "SO_PEERCRED"):
        size = struct.calcsize("3i")
        cred = conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, size)
        return struct.unpack("3i", cred)[0]
    return 0


def _is_daemon(pid: int) -> bool:
    command = subprocess.run(
        ["ps", "-ww", "-o", "command=", "-p", str(pid)],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=2,
    ).stdout
    return command.strip().endswith(b"src/daemon.py")
