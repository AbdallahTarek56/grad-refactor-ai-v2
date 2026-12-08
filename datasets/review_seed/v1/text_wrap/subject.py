"""Greedy text wrapping that breaks over-long words without inserting hyphens."""

from __future__ import annotations

from dataclasses import dataclass


def _chunks(word: str, size: int) -> list[str]:
    return [word[i : i + size] for i in range(0, len(word), size)]


@dataclass
class Wrapper:
    """Wrap text to `width` columns.

    `indent` is put in front of every line except the first, which gets
    `first_indent` (defaulting to `indent`). Indents count toward the width.
    With break_long_words=False a word longer than the room on a line is put
    on its own line unbroken (so that line may exceed the width).
    """

    width: int
    indent: str = ""
    first_indent: str | None = None
    break_long_words: bool = True

    def __post_init__(self) -> None:
        if self.width < 1:
            raise ValueError("width must be at least 1")
        first = self.indent if self.first_indent is None else self.first_indent
        if len(first) >= self.width or len(self.indent) >= self.width:
            raise ValueError("indent leaves no room for text")

    def _prefix(self, line_number: int) -> str:
        if line_number == 0 and self.first_indent is not None:
            return self.first_indent
        return self.indent

    def wrap(self, text: str) -> list[str]:
        """Return the wrapped lines, indents included.

        Any run of whitespace (spaces, tabs, newlines) counts as one break
        point and is never kept at a line end. Words are placed greedily: a
        word joins the current line when line + space + word still fits in
        the width (fitting exactly is allowed). A word longer than a full
        line is cut into pieces of the available room with no hyphen.
        Empty or whitespace-only text gives [].
        """
        lines: list[str] = []
        current: list[str] = []
        used = 0
        for word in text.split():
            room = self.width - len(self._prefix(len(lines)))
            if len(word) > room and self.break_long_words:
                if current:
                    lines.append(self._prefix(len(lines)) + " ".join(current))
                    current, used = [], 0
                    room = self.width - len(self._prefix(len(lines)))
                pieces = _chunks(word, room)
                for piece in pieces[:-1]:
                    lines.append(self._prefix(len(lines)) + piece)
                word = pieces[-1]
                room = self.width - len(self._prefix(len(lines)))
            needed = len(word) if not current else used + 1 + len(word)
            if current and needed > room:
                lines.append(self._prefix(len(lines)) + " ".join(current))
                current, used = [word], len(word)
            else:
                current.append(word)
                used = needed
        if current:
            lines.append(self._prefix(len(lines)) + " ".join(current))
        return lines

    def fill(self, text: str) -> str:
        """Return wrap(text) joined with "\\n" ("" for empty text)."""
        return "\n".join(self.wrap(text))


def wrap_paragraphs(text: str, width: int) -> str:
    """Wrap each paragraph separately and join them with one blank line.

    Paragraphs are separated by one or more lines that are empty or only
    whitespace. Leading and trailing blank lines are dropped.
    """
    paragraphs: list[str] = []
    current: list[str] = []
    for line in text.splitlines():
        if line.strip():
            current.append(line)
        elif current:
            paragraphs.append(" ".join(current))
            current = []
    if current:
        paragraphs.append(" ".join(current))
    wrapper = Wrapper(width)
    return "\n\n".join(wrapper.fill(p) for p in paragraphs)


def justify(line: str, width: int) -> str:
    """Stretch `line` to exactly `width` by widening the gaps between words.

    Words are the whitespace-separated parts. Extra spaces are spread as
    evenly as possible, with the leftover going to the leftmost gaps. A
    line with one word is padded on the right. Raises ValueError when the
    words with single spaces are already longer than `width`.
    """
    words = line.split()
    if not words:
        return " " * width
    plain = " ".join(words)
    if len(plain) > width:
        raise ValueError("line is longer than the width")
    if len(words) == 1:
        return plain + " " * (width - len(plain))
    gaps = len(words) - 1
    spaces = width - sum(len(word) for word in words)
    base, extra = divmod(spaces, gaps)
    out = []
    for index, word in enumerate(words[:-1]):
        out.append(word + " " * (base + (1 if index < extra else 0)))
    out.append(words[-1])
    return "".join(out)


def truncate(text: str, width: int, ellipsis: str = "...") -> str:
    """Shorten `text` to at most `width` characters.

    Text of length <= width is returned unchanged. Otherwise the text is cut
    to width - len(ellipsis) characters, trailing spaces are removed, and the
    ellipsis is appended. Raises ValueError when width < len(ellipsis).
    """
    if width < len(ellipsis):
        raise ValueError("width cannot hold the ellipsis")
    if len(text) <= width:
        return text
    return text[: width - len(ellipsis)].rstrip() + ellipsis


def raggedness(lines: list[str], width: int) -> int:
    """Sum of (width - len(line)) squared over all lines except the last.

    A lower number means a more even right edge. Fewer than two lines gives
    0. A line longer than `width` raises ValueError.
    """
    total = 0
    for line in lines[:-1]:
        slack = width - len(line)
        if slack < 0:
            raise ValueError(f"line exceeds width: {line!r}")
        total += slack * slack
    if lines and len(lines[-1]) > width:
        raise ValueError(f"line exceeds width: {lines[-1]!r}")
    return total
