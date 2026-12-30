"""SessionStart stops the 0.3.1 daemon of this project and nothing else."""

import hashlib
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

from tests.helpers import HookTestCase

from src import old_daemon

# Answers like the 0.3.1 daemon, as far as stopping it is concerned.
SERVER = """
import os, socket
directory, reply = os.environ["DIR"], os.environ["REPLY"]
server = socket.socket(socket.AF_UNIX)
server.bind(directory + "/clflmgr.sock")
server.listen()
print("ready", flush=True)
while True:
    conn, _ = server.accept()
    conn.recv(4096)
    conn.sendall(reply.encode() + b"\\n")
    conn.close()
"""


class OldDaemonTest(HookTestCase):
    def setUp(self):
        super().setUp()
        self.old_dir = self.old_dir_for(self.project)

    def old_dir_for(self, project: Path) -> Path:
        digest = hashlib.sha256(str(project).encode()).hexdigest()[:12]
        path = Path("/tmp/clflmgr") / digest
        path.mkdir(parents=True)
        self.addCleanup(shutil.rmtree, path)
        return path

    def serve(self, script: str, directory: Path, reply='{"ok": true}'):
        path = self.tmp / "clflmgr 0.3.1" / script
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(SERVER)
        process = subprocess.Popen(
            [sys.executable, str(path)],
            stdout=subprocess.PIPE,
            env={**self.env, "DIR": str(directory), "REPLY": reply},
        )
        self.addCleanup(process.stdout.close)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        self.assertEqual(process.stdout.readline(), b"ready\n")
        return process

    def assert_running(self, process):
        time.sleep(0.2)
        self.assertIsNone(process.poll())

    def test_daemon_is_stopped(self):
        daemon = self.serve("src/daemon.py", self.old_dir)
        self.assertEqual(self.start_session(), "")
        self.assertEqual(daemon.wait(timeout=5), -15)

    def test_the_system_names_the_process_behind_the_socket(self):
        # Uses a different system call on macOS and Linux.
        daemon = self.serve("src/daemon.py", self.old_dir)
        with socket.socket(socket.AF_UNIX) as conn:
            conn.connect(str(self.old_dir / "clflmgr.sock"))
            self.assertEqual(old_daemon._peer_pid(conn), daemon.pid)
            # Let it answer, or it prints a traceback about the closed connection.
            conn.sendall(b"ping\n")
            conn.recv(4096)

    def test_daemon_of_a_subdirectory_session_is_stopped(self):
        sub = self.project / "sub"
        daemon = self.serve("src/daemon.py", self.old_dir_for(sub))
        self.start_session(cwd=str(sub))
        self.assertEqual(daemon.wait(timeout=5), -15)

    def test_daemon_of_another_project_keeps_running(self):
        daemon = self.serve("src/daemon.py", self.old_dir_for(self.tmp / "other"))
        self.start_session()
        self.assert_running(daemon)

    def test_process_named_in_a_stale_pid_file_keeps_running(self):
        bystander = subprocess.Popen(["sleep", "30"])
        self.addCleanup(bystander.wait)
        self.addCleanup(bystander.kill)
        (self.old_dir / "clflmgr.pid").write_text(str(bystander.pid))
        self.start_session()
        self.assert_running(bystander)

        # The PID file is not believed even if a real daemon answers.
        daemon = self.serve("src/daemon.py", self.old_dir)
        self.start_session()
        self.assertEqual(daemon.wait(timeout=5), -15)
        self.assert_running(bystander)

    def test_other_programs_on_the_socket_keep_running(self):
        for script, reply in [
            ("src/server.py", '{"ok": true}'),
            ("src/daemon.py", '{"error": "what?"}'),
            ("src/daemon.py", "hello"),
        ]:
            with self.subTest(script=script, reply=reply):
                (self.old_dir / "clflmgr.sock").unlink(missing_ok=True)
                process = self.serve(script, self.old_dir, reply)
                self.assertEqual(self.start_session(), "")
                self.assert_running(process)
