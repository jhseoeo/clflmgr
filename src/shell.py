"""Splits a shell command into the parts that `segment_start` rules match against.

This is a scanner, not a shell parser. It knows just enough syntax to tell the
separators between commands from the same characters inside quotes, redirections,
comments, and heredocs.
"""

from __future__ import annotations

import re

# <<EOF, <<-EOF, <<'EOF', <<"EOF", <<\EOF (but not the here-string <<<)
_HEREDOC = re.compile(
    r"<<(?P<dash>-?)[ \t]*"
    r"(?:'(?P<single>[^'\n]*)'|\"(?P<double>[^\"\n]*)\"|(?P<bare>[^\s'\"`;&|<>()]+))"
)


def split_segments(command: str) -> list[str]:
    """Split at &&, ||, ;, |, a lone &, and newlines.

    Not split: quoted text, redirections (2>&1, &>), a line ending in a
    backslash, comments, and heredoc bodies. A heredoc body stays in the segment
    of the command that opened it, because it is usually data.
    """
    scanner = _Scanner(command)
    scanner.scan(0)
    segments = scanner.segments()
    return segments if segments else [command]


class _Scanner:
    def __init__(self, text: str):
        self.text = text
        # Ranges to leave out of the segments: (start, end, starts a new segment)
        self._cuts: list[tuple[int, int, bool]] = []
        # Start of "$(" → end. Failed scans are kept too, so none runs twice.
        self._substitutions: dict[int, int | None] = {}

    def segments(self) -> list[str]:
        parts = [""]
        start = 0
        for cut_start, cut_end, is_separator in self._cuts:
            parts[-1] += self.text[start:cut_start]
            if is_separator:
                parts.append("")
            start = cut_end
        parts[-1] += self.text[start:]
        return [part.strip() for part in parts if part.strip()]

    def scan(self, pos: int, nested: bool = False) -> int | None:
        """Walk unquoted text from pos.

        At the top level, record cuts up to the end of the text. When nested,
        record nothing and return the position after the ")" that closes the
        substitution, or None if it is never closed.
        """
        text = self.text
        begin = pos
        depth = 1
        last_redirect = -2  # position of the last unquoted < or >
        escape_end = -1
        segment_start = pos
        heredocs: list[tuple[bool, str]] = []

        def cut(start: int, end: int, is_separator: bool = True) -> int:
            nonlocal segment_start
            if not nested:
                self._cuts.append((start, end, is_separator))
            if is_separator:
                segment_start = end
            return end

        while pos < len(text):
            ch = text[pos]
            if ch == "\\":
                if text.startswith("\\\n", pos):
                    cut(pos, pos + 2, is_separator=False)  # line continuation
                pos = escape_end = pos + 2
            elif ch in "'\"" or text.startswith("$'", pos):
                pos = self._skip_quoted(pos)
            elif ch == "#" and (
                pos == begin
                or (text[pos - 1] in " \t\n;&|(" and pos != escape_end)
            ):
                newline = text.find("\n", pos)
                pos = newline if newline != -1 else len(text)
            elif text.startswith("<<<", pos):
                pos += 3
            elif text.startswith("<<", pos) and _HEREDOC.match(text, pos):
                match = _HEREDOC.match(text, pos)
                word = match["single"] or match["double"] or match["bare"] or ""
                heredocs.append((bool(match["dash"]), word.replace("\\", "")))
                pos = match.end()
            elif ch == "\n":
                body_end = self._skip_heredoc_bodies(pos, heredocs)
                heredocs = []
                if text[segment_start:pos].strip():
                    pos = body_end
                # Otherwise the line ended in an operator, as in "cat <<EOF |".
                # The body must not become the start of the next segment.
                pos = cut(pos, max(pos, body_end) + 1)
            elif ch in "&|" and last_redirect == pos - 1:
                pos += 1  # 2>&1, <&3, >|
            elif text.startswith("&>", pos):
                pos += 1
            elif text.startswith(("&&", "||", "|&"), pos):
                pos = cut(pos, pos + 2)
            elif ch in ";|&":
                pos = cut(pos, pos + 1)
            elif nested and ch == ")" and depth == 1:
                return pos + 1
            else:
                if ch in "<>":
                    last_redirect = pos
                elif ch == "(":
                    depth += 1
                elif ch == ")":
                    depth -= 1
                pos += 1
        return None if nested else pos

    def _skip_quoted(self, pos: int) -> int:
        """Return the position after the quoted string that opens at pos."""
        text = self.text
        if text[pos] == "'":
            end = text.find("'", pos + 1)
            return end + 1 if end != -1 else len(text)

        quote = '"' if text[pos] == '"' else "'"  # the latter for $'...'
        pos += 1 if quote == '"' else 2
        while pos < len(text):
            if text[pos] == "\\":
                pos += 2
            elif text[pos] == quote:
                return pos + 1
            elif quote == '"' and text.startswith("$(", pos):
                # Quotes start over inside "$(...)", as in
                # git commit -m "$(cat <<'EOF' ... EOF)"
                if pos not in self._substitutions:
                    self._substitutions[pos] = self.scan(pos + 2, nested=True)
                pos = self._substitutions[pos] or pos + 2
            else:
                pos += 1
        return len(text)

    def _skip_heredoc_bodies(self, pos: int, heredocs: list[tuple[bool, str]]) -> int:
        """Return the end of the last terminator line, given the newline at pos.

        A "<<" whose terminator never appears is ignored. That is how the shift
        in $((1 << 2)) is told apart from a heredoc.
        """
        for strip_tabs, word in heredocs:
            start = pos + 1
            while start < len(self.text):
                newline = self.text.find("\n", start)
                end = newline if newline != -1 else len(self.text)
                line = self.text[start:end].rstrip("\r")
                if (line.lstrip("\t") if strip_tabs else line) == word:
                    pos = end
                    break
                start = end + 1
        return pos
