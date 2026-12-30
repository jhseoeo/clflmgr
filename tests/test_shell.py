"""Splitting shell commands for segment_start."""

import time
import unittest

from tests.helpers import HookTestCase, rule

from src.shell import split_segments

COMMIT_WITH_HEREDOC = """git commit -m "$(cat <<'EOF'
Fix "quoted" thing; don't break & keep going

git push --force is only mentioned here
EOF
)" """


class SplitTest(unittest.TestCase):
    def check(self, cases):
        for command, expected in cases:
            with self.subTest(command=command):
                self.assertEqual(split_segments(command), expected)

    def test_separators(self):
        self.check([
            ("a && b || c; d | e", ["a", "b", "c", "d", "e"]),
            ("a\nb\r\nc", ["a", "b", "c"]),
            ("a & b", ["a", "b"]),
            ("a &", ["a"]),
            ("a &\nb", ["a", "b"]),
            ("a |& b", ["a", "b"]),
            ("a &&\n  b |\n  c", ["a", "b", "c"]),
            ("a\n\n\nb", ["a", "b"]),
            ("", [""]),
            ("| a", ["a"]),
        ])

    def test_redirections_are_not_separators(self):
        self.check([
            ("a 2>&1", ["a 2>&1"]),
            ("a >&2 b", ["a >&2 b"]),
            ("a &> f", ["a &> f"]),
            ("a &>> f", ["a &>> f"]),
            ("a <&3", ["a <&3"]),
            ("a >| f", ["a >| f"]),
            ("a 2>&1 & b", ["a 2>&1", "b"]),
            ("a 2>&1 | b", ["a 2>&1", "b"]),
        ])

    def test_quoted_and_escaped_text_is_not_split(self):
        self.check([
            ("a 'x\ny & z; w'", ["a 'x\ny & z; w'"]),
            ('a "x\ny & z; w"', ['a "x\ny & z; w"']),
            (r'a "x \" & y" & b', [r'a "x \" & y"', "b"]),
            (r"a $'it\'s & x' & b", [r"a $'it\'s & x'", "b"]),
            (r"find . -exec ls {} \; & b", [r"find . -exec ls {} \;", "b"]),
            (r"a x\&y", [r"a x\&y"]),
            ('a "$(b "c & d" & e)" & f', ['a "$(b "c & d" & e)"', "f"]),
            ('a "$(b; c" & d', ['a "$(b; c"', "d"]),
        ])

    def test_line_continuation_joins_lines(self):
        self.check([
            ("git push \\\n  --force", ["git push   --force"]),
            ("a \\\n && b", ["a", "b"]),
        ])

    def test_comments(self):
        self.check([
            ("# don't stop\ngit commit", ["# don't stop", "git commit"]),
            ("a # x; y & z\nb", ["a # x; y & z", "b"]),
            ("a x#y & b", ["a x#y", "b"]),
            (r"a x\ #y & b", [r"a x\ #y", "b"]),
            ("a $(x)#y & b", ["a $(x)#y", "b"]),
        ])

    def test_heredoc_body_stays_with_its_command(self):
        for opening in ("<<EOF", "<< EOF", "<<'EOF'", '<<"EOF"', "<<\\EOF"):
            command = f"cat {opening} > f\nit's; x & y\n\nEOF not yet\nEOF"
            self.check([(command + "\nb", [command, "b"])])
        self.check([
            ("cat <<-EOF\n\tx\n\tEOF\nb", ["cat <<-EOF\n\tx\n\tEOF", "b"]),
            ("cat <<A <<B\nx\nA\ny\nB\nc", ["cat <<A <<B\nx\nA\ny\nB", "c"]),
            ("cat <<EOF && b\nx\nEOF\nc", ["cat <<EOF", "b\nx\nEOF", "c"]),
            ("cat <<EOF |\nx\nEOF\nb", ["cat <<EOF", "b"]),
            (COMMIT_WITH_HEREDOC, [COMMIT_WITH_HEREDOC.strip()]),
            (COMMIT_WITH_HEREDOC + "&& b", [COMMIT_WITH_HEREDOC.strip(), "b"]),
        ])

    def test_things_that_look_like_heredocs(self):
        self.check([
            ("a <<< x\nb", ["a <<< x", "b"]),
            ("a $((1 << 2))\nb", ["a $((1 << 2))", "b"]),
        ])

    def test_pathological_input_is_fast(self):
        started = time.time()
        split_segments('"$(' * 200)
        split_segments("cat <<EOF\n" + "it's a line; & more\n" * 5000 + "EOF\nb")
        self.assertLess(time.time() - started, 2)


class SegmentStartRuleTest(HookTestCase):
    def test_commands_after_a_newline_or_ampersand_are_blocked(self):
        self.write_rules(rule("commit", r"git commit\b", match_mode="segment_start"))
        self.start_session()
        for command in ("cd x\ngit commit -m a", "sleep 1 & git commit -m a"):
            with self.subTest(command=command):
                self.assertIsNotNone(self.attempt(command))
                self.assertIsNone(self.attempt(command))

    def test_mentions_are_not_blocked(self):
        self.write_rules(rule("push", "git push", match_mode="segment_start"))
        self.start_session()
        self.assertIsNone(self.attempt('echo "\ngit push"'))
        self.assertIsNone(self.attempt(COMMIT_WITH_HEREDOC))
        self.assertIsNone(self.attempt("cat > f <<'EOF'\ngit push\nEOF"))
