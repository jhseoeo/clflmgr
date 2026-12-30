"""The plugin works when it is installed under a path that contains spaces."""

import shutil

from tests.helpers import REPO_ROOT, HookTestCase, rule


class SpacesInPathTest(HookTestCase):
    def setUp(self):
        super().setUp()
        self.plugin_root = self.tmp / "Application Support" / "clflmgr plugin"
        for name in ("config", "hooks", "src"):
            shutil.copytree(REPO_ROOT / name, self.plugin_root / name)

    def test_hooks_run(self):
        self.write_rules(rule("commit", "git commit"))
        self.assertEqual(self.start_session(), "")
        self.assertIsNone(self.attempt("ls"))
        self.assertEqual(self.attempt("git commit"), "note for commit")
        self.assertIsNone(self.attempt("git commit"))

    def test_cli_runs(self):
        self.write_rules(rule("commit", "git commit"))
        self.assertIn('"commit"', self.cli("list-rules").stdout)
