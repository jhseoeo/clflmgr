"""client.py reads the same files as the hooks, from any directory."""

import json

from tests.helpers import REPO_ROOT, HookTestCase, rule


class CliTest(HookTestCase):
    def test_list_rules(self):
        self.write_rules(rule("commit", "git commit"))
        for env in ({}, {"PYTHONPATH": str(REPO_ROOT)}):
            result = self.cli("list-rules", **env)
            self.assertEqual((result.returncode, result.stderr), (0, ""))
            self.assertEqual(json.loads(result.stdout)[0]["id"], "commit")

    def test_list_flags(self):
        self.write_rules(rule("commit", "git commit"), rule("push", "git push"))
        self.assertEqual(self.cli("list-flags").stdout, "[]\n")
        self.attempt("git commit", session="a")
        self.attempt("git push", session="b")
        flags = json.loads(self.cli("list-flags").stdout)
        self.assertEqual(
            [(f["session_id"], f["rule_id"]) for f in flags],
            [("a", "commit"), ("b", "push")],
        )
        self.assertTrue(0 < flags[0]["remaining"] <= 30)
        self.assertEqual(len(json.loads(self.cli("list-flags", "b").stdout)), 1)
        self.attempt("git commit", session="a")
        self.assertEqual(self.cli("list-flags", "a").stdout, "[]\n")

    def test_reload_says_it_is_not_needed(self):
        self.write_rules(rule("commit", "git commit"))
        result = self.cli("reload")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(json.loads(result.stdout), {"ok": True, "count": 1})
        self.assertIn("no longer needed", result.stderr)

    def test_problems_are_printed(self):
        self.write_rules(rule("bad", "foo("), rule("good", "x"))
        result = self.cli("list-rules")
        self.assertEqual(result.returncode, 1)
        self.assertIn('rule "bad" is not used', result.stderr)
        self.assertEqual([r["id"] for r in json.loads(result.stdout)], ["good"])

    def test_wrong_directory_is_pointed_out(self):
        self.write_rules(rule("commit", "git commit"))
        result = self.cli("list-rules", cwd=self.tmp)
        self.assertEqual((result.returncode, result.stdout), (0, "[]\n"))
        self.assertIn(f"in {self.tmp}", result.stderr)

    def test_unknown_command(self):
        result = self.cli("ping")
        self.assertEqual((result.returncode, result.stdout), (1, ""))
        self.assertIn("Usage", result.stderr)
