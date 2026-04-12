"""Per-project socket/PID path calculation utility.

All modules (daemon, init, gate, client) compute paths through this module.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

BASE_DIR = Path("/tmp/clflmgr")


def project_hash(project_dir: str) -> str:
    return hashlib.sha256(project_dir.encode()).hexdigest()[:12]


def get_socket_dir(project_dir: str) -> Path:
    return BASE_DIR / project_hash(project_dir)


def get_socket_path(project_dir: str) -> Path:
    return get_socket_dir(project_dir) / "clflmgr.sock"


def get_pid_path(project_dir: str) -> Path:
    return get_socket_dir(project_dir) / "clflmgr.pid"
