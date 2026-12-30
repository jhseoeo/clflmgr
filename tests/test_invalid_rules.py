"""One bad rule does not disable the others, and the user is told about it."""

import json

from tests.helpers import HookTestCase, rule

GOOD = rule("good", "git commit")


class InvalidRuleTest(HookTestCase):
    def notice(self, result) -> str:
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        return json.loads(result.stdout)["systemMessage"] if result.stdout else ""

    def test_valid_file_shows_nothing(self):
        self.write_rules(GOOD)
        self.assertEqual(self.notice(self.start_session()), "")

    def test_missing_file_shows_nothing(self):
        self.assertEqual(self.notice(self.start_session()), "")

    def test_bad_entries_are_skipped_and_reported(self):
        no_message = rule("no-message", "x")
        del no_message["message"]
        for bad, expected in [
            (rule("bad", "foo("), 'rule "bad" is not used: invalid pattern: '),
            (no_message, 'rule "no-message" is not used: missing message'),
            (rule("bad", None), "pattern must be a string"),
            (rule("bad", "x", timeout="30"), "timeout must be a number"),
            ("git push", "rule #1 is not used: a rule must be a JSON object"),
        ]:
            with self.subTest(bad=bad):
                self.write_rules(bad, GOOD)
                self.assertIn(expected, self.notice(self.start_session()))
                self.assertEqual(self.attempt("git commit"), "note for good")
                self.assertIsNone(self.attempt("git commit"))
                self.stop_daemon()

    def test_unknown_match_mode_still_works_as_regex(self):
        self.write_rules(rule("typo", "git commit", match_mode="segment-start"))
        self.assertIn('unknown match_mode "segment-start"', self.notice(self.start_session()))
        self.assertIsNotNone(self.attempt('echo "git commit"'))

    def test_broken_json_is_reported_and_blocks_nothing(self):
        for text in ('{"rules": [', "[]", '{"rules": {}}'):
            with self.subTest(text=text):
                self.rules_path.write_text(text)
                notice = self.notice(self.start_session(wait=False))
                self.assertIn(str(self.rules_path), notice)
                self.assertIn("No clflmgr rules are active", notice)
                self.assertIsNone(self.attempt("git commit"))

    def test_problems_are_reported_when_the_daemon_is_already_running(self):
        self.write_rules(GOOD)
        self.start_session()
        self.rules_path.write_text("{")
        self.assertIn("Rules loaded earlier stay active", self.notice(self.start_session()))
        self.assertIn("not valid JSON", json.loads(self.cli("reload").stdout)["error"])
        self.assertIsNotNone(self.attempt("git commit"))

    def test_reload_reports_problems(self):
        self.write_rules(rule("bad", "foo("), GOOD)
        self.start_session()
        response = json.loads(self.cli("reload").stdout)
        self.assertEqual((response["ok"], response["count"]), (True, 1))
        self.assertEqual(len(response["problems"]), 1)

    def test_editing_rules_from_the_cli_keeps_invalid_entries(self):
        bad = rule("bad", "foo(", note="mine")
        self.write_rules(bad, GOOD)
        self.start_session()

        def saved():
            return json.loads(self.rules_path.read_text())["rules"]

        self.cli("add-rule", json.dumps(rule("new", "x")))
        self.assertEqual({r["id"] for r in saved()}, {"bad", "good", "new"})
        self.assertIn(bad, saved())

        error = json.loads(self.cli("add-rule", json.dumps(rule("worse", "("))).stdout)
        self.assertIn("invalid pattern", error["error"])

        self.cli("remove-rule", "bad")
        self.assertEqual({r["id"] for r in saved()}, {"good", "new"})
