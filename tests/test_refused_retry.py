"""A retry refused at the permission prompt does not use up the pass."""

import json

from tests.helpers import HookTestCase, rule


class RefusedRetryTest(HookTestCase):
    def setUp(self):
        super().setUp()
        self.write_rules(rule("commit", "git commit"))
        self.start_session()
        self.assertIsNotNone(self.attempt("git commit -m a"))

    def test_attempt_after_a_refused_retry_passes(self):
        self.assertIsNone(self.attempt("git commit -m b", then=None))
        self.assertIsNone(self.attempt("git commit -m c"))
        self.assertIsNotNone(self.attempt("git commit -m d"))

    def test_a_command_that_ran_and_failed_uses_the_pass(self):
        self.assertIsNone(self.attempt("git commit", then="PostToolUseFailure"))
        self.assertIsNotNone(self.attempt("git commit"))

    def test_other_calls_do_not_use_the_pass(self):
        self.assertIsNone(self.attempt("git status"))
        self.assertIsNone(self.attempt("git commit", then=None))
        self.assertIsNone(self.attempt("git status"))
        self.assertIsNone(self.attempt("git commit"))

    def test_pass_is_used_when_the_command_changes_directory(self):
        # PostToolUse reports the directory the command moved to.
        self.assertIsNone(
            self.attempt("cd sub && git commit", then=None, tool_use_id="moved")
        )
        self.run_hook(
            "PostToolUse", tool_use_id="moved", cwd=str(self.project / "sub")
        )
        self.assertIsNotNone(self.attempt("git commit"))

    def test_checks_without_a_tool_use_id_use_the_pass_at_once(self):
        # Hooks from an older plugin version, and "client.py check".
        for expected in (True, False):
            result = self.cli("check", "session-a", "Bash", "git commit")
            self.assertEqual(json.loads(result.stdout)["allowed"], expected)
