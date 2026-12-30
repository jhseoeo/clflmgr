"""One bad rule does not disable the others, and the user is told about it."""

from tests.helpers import HookTestCase, rule

GOOD = rule("good", "git commit")


class InvalidRuleTest(HookTestCase):
    def test_valid_or_missing_file_shows_nothing(self):
        self.assertEqual(self.start_session(), "")
        self.assertFalse(self.state_dir.exists())
        self.write_rules(GOOD)
        self.assertEqual(self.start_session(), "")

    def test_bad_entries_are_skipped_and_reported(self):
        no_message = rule("no-message", "x")
        del no_message["message"]
        for number, (bad, expected) in enumerate([
            (rule("bad", "foo("), 'rule "bad" is not used: invalid pattern: '),
            (no_message, 'rule "no-message" is not used: missing message'),
            (rule("bad", None), "pattern must be a string"),
            (rule("bad", "x", timeout="30"), "timeout must be a number"),
            ("git push", "rule #1 is not used: a rule must be a JSON object"),
        ]):
            with self.subTest(bad=bad):
                session = f"s{number}"
                self.write_rules(bad, GOOD)
                self.assertIn(expected, self.start_session(session_id=session))
                self.assertEqual(self.attempt("git commit", session), "note for good")
                self.assertIsNone(self.attempt("git commit", session))

    def test_unknown_match_mode_still_works_as_regex(self):
        self.write_rules(rule("typo", "git commit", match_mode="segment-start"))
        self.assertIn('unknown match_mode "segment-start"', self.start_session())
        self.assertIsNotNone(self.attempt('echo "git commit"'))

    def test_broken_file_is_reported_and_blocks_nothing(self):
        for text in ('{"rules": [', "[]", '{"rules": {}}'):
            with self.subTest(text=text):
                self.rules_path.write_text(text)
                notice = self.start_session()
                self.assertIn(str(self.rules_path), notice)
                self.assertIn("off until it is fixed", notice)
                self.assertIsNone(self.attempt("git commit"))

    def test_file_broken_during_a_session_is_reported_once(self):
        self.write_rules(GOOD)
        self.start_session()
        self.assertIsNone(self.attempt("ls"))

        self.rules_path.write_text("{")
        self.assertIn("not valid JSON", self.call("ls")["systemMessage"])
        self.assertEqual(self.call("ls"), {})
        self.assertEqual(self.call("git commit"), {})
        # Another session has not seen it yet.
        self.assertIn("systemMessage", self.call("ls", session="session-b"))

        # A different problem is news. The rest of the file works again.
        self.write_rules(rule("bad", "foo("), GOOD)
        output = self.call("git commit")
        self.assertIn('rule "bad"', output["systemMessage"])
        self.assertEqual(self.block_message(output), "note for good")
        self.assertIsNone(self.attempt("git commit"))

        # So is the first one, if it comes back after a fix.
        self.write_rules(GOOD)
        self.assertIsNone(self.attempt("ls"))
        self.rules_path.write_text("{")
        self.assertIn("systemMessage", self.call("ls"))

    def test_parallel_calls_report_once(self):
        self.rules_path.write_text("{")
        call = {"tool_name": "Bash", "tool_input": {"command": "ls"}}
        running = [self.start_hook("PreToolUse", **call) for _ in range(8)]
        outputs = [self.finish_hook(p) for p in running]
        self.assertEqual(sum("systemMessage" in o for o in outputs), 1)
