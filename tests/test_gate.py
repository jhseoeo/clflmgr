"""Block-once behavior, end to end: hook command → gate.py → daemon."""

import time

from tests.helpers import HookTestCase, rule


class BlockOnceTest(HookTestCase):
    def test_first_attempt_is_blocked_and_retry_passes(self):
        self.write_rules(rule("commit", "git commit"))
        self.start_session()
        self.assertEqual(self.attempt("git commit -m a"), "note for commit")
        self.assertIsNone(self.attempt("git commit -m b"))
        self.assertEqual(self.attempt("git commit -m c"), "note for commit")

    def test_unmatched_calls_pass(self):
        self.write_rules(rule("commit", "git commit"))
        self.start_session()
        self.assertIsNone(self.attempt("git status"))
        self.assertIsNone(
            self.attempt("", tool_name="Write", tool_input={"file_path": "git commit"})
        )

    def test_several_matching_rules_block_once_together(self):
        self.write_rules(rule("add", "git add"), rule("commit", "git commit"))
        self.start_session()
        command = "git add . && git commit -m a"
        self.assertEqual(self.attempt(command), "note for add\n\nnote for commit")
        self.assertIsNone(self.attempt(command))

    def test_sessions_do_not_share_flags(self):
        self.write_rules(rule("commit", "git commit"))
        self.start_session()
        self.assertIsNotNone(self.attempt("git commit", session="session-a"))
        self.assertIsNotNone(self.attempt("git commit", session="session-b"))
        self.assertIsNone(self.attempt("git commit", session="session-a"))
        self.assertIsNone(self.attempt("git commit", session="session-b"))

    def test_flag_expires(self):
        self.write_rules(rule("commit", "git commit", timeout=1))
        self.start_session()
        self.assertIsNotNone(self.attempt("git commit"))
        time.sleep(1.3)
        self.assertIsNotNone(self.attempt("git commit"))

    def test_calls_pass_without_a_daemon(self):
        self.write_rules(rule("commit", "git commit"))
        self.assertIsNone(self.attempt("git commit"))


class RuleFileCompatibilityTest(HookTestCase):
    """Rule files written for earlier versions keep working unchanged."""

    def test_defaults(self):
        self.write_rules(rule("push", "git push"))
        self.start_session()
        # No match_mode means "regex", which searches anywhere.
        self.assertIsNotNone(self.attempt('echo "git push"'))

    def test_each_tool_matches_its_own_field(self):
        self.write_rules(
            rule("env", r"\.env$", matcher="Write"),
            rule("glob", r"\*\*", matcher="Glob"),
            rule("other", '"url": "http:', matcher="WebFetch"),
        )
        self.start_session()
        for tool, tool_input in [
            ("Write", {"file_path": "/a/.env", "content": "x"}),
            ("Glob", {"pattern": "**/*.py"}),
            ("WebFetch", {"url": "http://example.com"}),
        ]:
            with self.subTest(tool=tool):
                self.assertIsNotNone(
                    self.attempt("", tool_name=tool, tool_input=tool_input)
                )
        self.assertIsNone(
            self.attempt(
                "", tool_name="Write", tool_input={"file_path": "a", "content": ".env"}
            )
        )
