"""A tiny template renderer: {{ name }} placeholders with HTML escaping."""

from __future__ import annotations

from typing import Any, Callable

_ESCAPES = {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}

FILTERS: dict[str, Callable[[str], str]] = {
    "upper": str.upper,
    "lower": str.lower,
    "title": str.title,
    "strip": str.strip,
}


class TemplateSyntaxError(ValueError):
    """Malformed template text; `position` is the 0-based index of the problem."""

    def __init__(self, message: str, position: int) -> None:
        super().__init__(f"{message} at position {position}")
        self.position = position


class MissingVariableError(KeyError):
    """Raised in strict mode when a placeholder has no value in the context."""


def escape_html(text: str) -> str:
    """Replace & < > " ' with HTML entities (&amp; &lt; &gt; &quot; &#39;).

    "&" is handled in the same single pass, so existing entities are
    escaped again ("&amp;" -> "&amp;amp;").
    """
    return "".join(_ESCAPES.get(char, char) for char in text)


def resolve(context: dict[str, Any], path: str) -> Any:
    """Look up a dotted path such as "user.name" in nested dicts or attributes.

    Each step uses the dict key when the current value is a dict, otherwise
    the attribute. Raises MissingVariableError naming the full path when
    any step is missing.
    """
    current: Any = context
    for part in path.split("."):
        if isinstance(current, dict):
            if part not in current:
                raise MissingVariableError(path)
            current = current[part]
        else:
            try:
                current = getattr(current, part)
            except AttributeError:
                raise MissingVariableError(path) from None
    return current


class Template:
    """A compiled template.

    "{{ path|filter|... }}" inserts a value; spaces inside the braces are
    ignored. Filters are upper, lower, title, strip and raw; "raw" turns
    off HTML escaping, which is otherwise applied last. A backslash before
    "{{" outputs a literal "{{".
    """

    def __init__(self, source: str) -> None:
        self.source = source
        self.parts: list[tuple[str, str, list[str]]] = self._compile(source)
        self.missing: list[str] = []

    @staticmethod
    def _compile(source: str) -> list[tuple[str, str, list[str]]]:
        parts: list[tuple[str, str, list[str]]] = []
        literal: list[str] = []
        i = 0
        while i < len(source):
            if source.startswith("\\{{", i):
                literal.append("{{")
                i += 3
                continue
            if source.startswith("{{", i):
                end = source.find("}}", i + 2)
                if end == -1:
                    raise TemplateSyntaxError("unclosed placeholder", i)
                pieces = [p.strip() for p in source[i + 2 : end].split("|")]
                name, filters = pieces[0], pieces[1:]
                if not name:
                    raise TemplateSyntaxError("empty placeholder", i)
                for flt in filters:
                    if flt != "raw" and flt not in FILTERS:
                        raise TemplateSyntaxError(f"unknown filter {flt!r}", i)
                if literal:
                    parts.append(("text", "".join(literal), []))
                    literal = []
                parts.append(("var", name, filters))
                i = end + 2
                continue
            literal.append(source[i])
            i += 1
        if literal:
            parts.append(("text", "".join(literal), []))
        return parts

    def placeholders(self) -> list[str]:
        """Return the distinct placeholder paths in order of first appearance."""
        seen: list[str] = []
        for kind, value, _ in self.parts:
            if kind == "var" and value not in seen:
                seen.append(value)
        return seen

    def render(self, context: dict[str, Any] | None = None, strict: bool = False) -> str:
        """Fill the placeholders from `context` and return the text.

        Values are converted with str() (None becomes ""), filters run left
        to right, then the result is HTML-escaped unless "raw" was used.
        A missing value raises MissingVariableError when strict, otherwise
        renders as "" and its path is recorded in `self.missing` (reset at
        the start of every render, one entry per occurrence).
        """
        context = context or {}
        self.missing = []
        out: list[str] = []
        for kind, value, filters in self.parts:
            if kind == "text":
                out.append(value)
                continue
            try:
                raw_value = resolve(context, value)
            except MissingVariableError:
                if strict:
                    raise
                self.missing.append(value)
                continue
            text = "" if raw_value is None else str(raw_value)
            for flt in filters:
                if flt != "raw":
                    text = FILTERS[flt](text)
            out.append(text if "raw" in filters else escape_html(text))
        return "".join(out)


def render(source: str, context: dict[str, Any] | None = None, strict: bool = False) -> str:
    """Compile `source` and render it once; see Template.render."""
    return Template(source).render(context, strict)
