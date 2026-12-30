"""Damaged or unusable state never keeps a command blocked."""

import json
import os
import time
import unittest

from tests.helpers import HookTestCase, rule


class StateFileTest(HookTestCase):
    def setUp(self):
        super().setUp()
        self.write_rules(rule("commit", "git commit"))

    def test_damaged_file_blocks_once_at_most(self):
        self.state_dir.mkdir(parents=True)
        for content in (
            b'{"shown": {"commit": 12',
            b"\xff\xfe\x00",
            b"[]",
            b"null",
            b'{"shown": ["commit"], "notice": 3}',
            b'{"shown": {"commit": "soon"}}',
            b'{"shown": {"commit": 99999999999}}',
            b"[" * 100000,
        ):
            with self.subTest(content=content[:40]):
                self.state_file().write_bytes(content)
                self.assertIsNotNone(self.attempt("git commit"))
                self.assertIsNone(self.attempt("git commit"))

    def test_unusable_state_is_reported_and_lets_calls_pass(self):
        self.state_dir.parent.mkdir()
        self.state_dir.write_text("a file where the directory should be")
        self.assertIn("will not be shown", self.start_session())
        for _ in range(2):
            output = self.call("git commit")
            self.assertIn("was not shown to Claude", output["systemMessage"])
            self.assertIsNone(self.block_message(output))
        self.assertEqual(self.call("ls"), {})

    @unittest.skipIf(os.geteuid() == 0, "root ignores permissions")
    def test_read_only_state_is_reported_and_lets_calls_pass(self):
        self.state_dir.mkdir(parents=True)
        self.state_dir.chmod(0o500)
        self.addCleanup(self.state_dir.chmod, 0o700)
        self.assertIn("not writable", self.start_session())
        self.assertIsNone(self.block_message(self.call("git commit")))
        # A broken rule file cannot be marked as reported, so only
        # SessionStart mentions it.
        self.rules_path.write_text("{")
        self.assertIn("not valid JSON", self.start_session())
        self.assertEqual(self.call("ls"), {})

    def test_session_id_cannot_leave_the_state_directory(self):
        self.assertIsNotNone(self.attempt("git commit", session="../../x"))
        self.assertIsNone(self.attempt("git commit", session="../../x"))
        self.assertEqual(os.listdir(self.state_dir), ["______x.json"])

    def test_old_files_are_removed_at_session_start(self):
        for session in ("old", "recent"):
            self.attempt("git commit", session=session)
        old = time.time() - 8 * 24 * 60 * 60
        os.utime(self.state_file("old"), (old, old))
        other = self.state_dir / "not-ours.txt"
        other.write_text("x")
        os.utime(other, (old, old))
        self.start_session()
        self.assertFalse(self.state_file("old").exists())
        self.assertTrue(self.state_file("recent").exists())
        self.assertTrue(other.exists())

    def test_file_holds_rule_ids_and_times(self):
        before = time.time()
        self.attempt("git commit")
        shown = json.loads(self.state_file().read_text())["shown"]
        self.assertEqual(list(shown), ["commit"])
        self.assertTrue(before <= shown["commit"] <= time.time())
