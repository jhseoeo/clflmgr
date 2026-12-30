"""Block-once behavior, end to end through the hook command."""

import json
import os
import time

from tests.helpers import HookTestCase, rule


class BlockOnceTest(HookTestCase):
    def test_first_attempt_is_blocked_and_retry_passes(self):
        self.write_rules(rule("commit", "git commit"))
        self.assertEqual(self.attempt("git commit -m a"), "note for commit")
        self.assertIsNone(self.attempt("git commit -m b"))
        self.assertEqual(self.attempt("git commit -m c"), "note for commit")

    def test_unmatched_calls_pass(self):
        self.write_rules(rule("commit", "git commit"))
        self.assertIsNone(self.attempt("git status"))
        self.assertIsNone(
            self.attempt("", tool_name="Write", tool_input={"file_path": "git commit"})
        )

    def test_several_matching_rules_block_once_together(self):
        self.write_rules(rule("add", "git add"), rule("commit", "git commit"))
        command = "git add . && git commit -m a"
        self.assertEqual(self.attempt(command), "note for add\n\nnote for commit")
        self.assertIsNone(self.attempt(command))

    def test_sessions_do_not_share_flags(self):
        self.write_rules(rule("commit", "git commit"))
        self.assertIsNotNone(self.attempt("git commit", session="session-a"))
        self.assertIsNotNone(self.attempt("git commit", session="session-b"))
        self.assertIsNone(self.attempt("git commit", session="session-a"))
        self.assertIsNone(self.attempt("git commit", session="session-b"))

    def test_flag_expires(self):
        self.write_rules(rule("commit", "git commit", timeout=1))
        self.assertIsNotNone(self.attempt("git commit"))
        time.sleep(1.3)
        self.assertIsNotNone(self.attempt("git commit"))

    def test_works_without_the_session_start_hook_and_leaves_no_process(self):
        self.write_rules(rule("commit", "git commit"))
        self.assertIsNotNone(self.attempt("git commit"))
        self.assertEqual(os.listdir(self.state_dir), ["session-a.json"])

    def test_parallel_calls_take_turns(self):
        # Whatever the order, block and pass must alternate: half of each.
        self.write_rules(rule("commit", "git commit"))
        calls = {"tool_name": "Bash", "tool_input": {"command": "git commit"}}
        for round_number in range(16):
            session = f"round-{round_number}"
            running = [
                self.start_hook("PreToolUse", session_id=session, **calls)
                for _ in range(8)
            ]
            blocked = [self.block_message(self.finish_hook(p)) for p in running]
            self.assertEqual(sum(m is not None for m in blocked), 4)


class ProjectDirectoryTest(HookTestCase):
    def setUp(self):
        super().setUp()
        self.write_rules(rule("commit", "git commit"))
        self.sub = str(self.project / "sub")

    def test_rules_apply_after_claude_changes_directory(self):
        self.assertIsNotNone(self.attempt("git commit", cwd=self.sub))
        self.assertIsNone(self.attempt("git commit"))

    def test_cwd_is_used_without_claude_project_dir(self):
        self.env["CLAUDE_PROJECT_DIR"] = ""
        self.assertIsNotNone(self.attempt("git commit"))
        self.assertIsNone(self.attempt("git commit", session="b", cwd=self.sub))

    def test_rules_of_a_parent_directory_do_not_apply(self):
        self.env["CLAUDE_PROJECT_DIR"] = self.sub
        self.assertIsNone(self.attempt("git commit"))


class EditedRulesTest(HookTestCase):
    def test_edits_apply_to_the_open_session(self):
        self.write_rules(rule("commit", "git commit"))
        self.start_session()
        self.assertEqual(self.attempt("git commit"), "note for commit")
        self.assertIsNone(self.attempt("git commit"))
        self.write_rules({**rule("commit", "git commit"), "message": "new note"})
        self.assertEqual(self.attempt("git commit"), "new note")
        self.write_rules()
        self.assertIsNone(self.attempt("git commit"))
        self.write_rules(rule("push", "git push"))
        self.assertEqual(self.attempt("git push"), "note for push")

    def test_edited_timeout_applies_to_a_flag_that_is_already_set(self):
        self.write_rules(rule("commit", "git commit", timeout=60))
        self.assertIsNotNone(self.attempt("git commit"))
        time.sleep(1.1)
        self.write_rules(rule("commit", "git commit", timeout=1))
        self.assertIsNotNone(self.attempt("git commit"))


class RuleFileCompatibilityTest(HookTestCase):
    """Rule files written for earlier versions keep working unchanged."""

    def test_defaults(self):
        self.write_rules(rule("push", "git push"))
        # No match_mode means "regex", which searches anywhere.
        self.assertIsNotNone(self.attempt('echo "git push"'))

    def test_each_tool_matches_its_own_field(self):
        self.write_rules(
            rule("env", r"\.env$", matcher="Write"),
            rule("glob", r"\*\*", matcher="Glob"),
            rule("other", '"url": "http:', matcher="WebFetch"),
        )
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

    def test_id_that_is_not_a_string(self):
        self.write_rules({**rule("x", "git commit"), "id": 5})
        self.assertIsNotNone(self.attempt("git commit"))
        self.assertIsNone(self.attempt("git commit"))

    def test_plugin_rules_are_overridden_by_id(self):
        from src.rules import load_rules

        (self.tmp / "config").mkdir()
        (self.tmp / "config" / "rules.json").write_text(
            json.dumps({"rules": [rule("a", "plugin"), rule("b", "plugin")]})
        )
        self.write_rules(rule("b", "project"))
        rules, notice = load_rules(str(self.tmp), str(self.project))
        self.assertEqual(
            ([(r.id, r.pattern) for r in rules], notice),
            ([("a", "plugin"), ("b", "project")], ""),
        )
