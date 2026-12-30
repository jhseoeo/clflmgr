"""client.py runs from any directory, with or without PYTHONPATH."""

import json
import shutil

from tests.helpers import REPO_ROOT, HookTestCase, rule


class CliTest(HookTestCase):
    def test_runs_without_pythonpath(self):
        self.write_rules(rule("commit", "git commit"))
        self.start_session()
        result = self.cli("ping")
        self.assertEqual((result.stdout, result.stderr), ("alive\n", ""))
        self.assertEqual(json.loads(self.cli("list-rules").stdout)[0]["id"], "commit")

    def test_runs_with_pythonpath(self):
        self.write_rules(rule("commit", "git commit"))
        self.start_session()
        result = self.cli("reload", PYTHONPATH=str(REPO_ROOT))
        self.assertEqual(json.loads(result.stdout), {"ok": True, "count": 1})

    def test_runs_from_a_plugin_path_with_spaces(self):
        self.plugin_root = self.tmp / "clflmgr plugin"
        for name in ("config", "hooks", "src"):
            shutil.copytree(REPO_ROOT / name, self.plugin_root / name)
        self.start_session()
        self.assertEqual(self.cli("ping").stdout, "alive\n")

    def test_without_a_daemon(self):
        # The working directory selects the project, and none is running here.
        self.assertEqual(self.cli("ping", cwd=self.tmp).stdout, "dead\n")
        result = self.cli("reload", cwd=self.tmp)
        self.assertEqual(result.returncode, 1)
        self.assertIn("No daemon is running for", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
