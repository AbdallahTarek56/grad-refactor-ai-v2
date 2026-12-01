"""Form builder: site owners define forms, visitors fill them in.

A form has a title and up to MAX_FIELDS fields. Field types come from
ALLOWED_FIELD_TYPES; select fields carry their choices, which owners type as a
Python-style list literal ("['Small', 'Large']") and which are parsed as data,
never run. Forms can also be imported from a JSON definition. Rendering escapes
every owner-written value. Each rendered form carries a one-time token tied to
the visitor's session, and a submission is only accepted with that token.
"""

from __future__ import annotations

import ast
import hmac
import html
import json
import re
import secrets
from dataclasses import dataclass

ALLOWED_FIELD_TYPES = ("text", "email", "number", "textarea", "select", "checkbox")
MAX_FIELDS = 30
MAX_CHOICES = 20
MAX_LABEL = 80
MAX_ANSWER = 2000
MAX_DEFINITION_BYTES = 16_000
FORM_TOKEN_BYTES = 24
FIELD_NAME = re.compile(r"[a-z][a-z0-9_]{0,31}")


@dataclass(frozen=True)
class Field:
    name: str
    label: str
    type: str
    required: bool = False
    choices: tuple[str, ...] = ()


def parse_choices(text: str) -> tuple[str, ...]:
    """Parse a list or tuple literal of strings into a tuple of choices.

    Raises ValueError when the text is not a literal, is not a list/tuple of
    strings, is empty, has more than MAX_CHOICES items or a duplicate.
    """
    try:
        value = ast.literal_eval(text.strip())
    except (ValueError, SyntaxError, TypeError, MemoryError, RecursionError):
        raise ValueError(f"choices are not a list literal: {text!r}") from None
    if not isinstance(value, (list, tuple)) or not all(isinstance(c, str) for c in value):
        raise ValueError("choices must be a list of strings")
    if not value or len(value) > MAX_CHOICES:
        raise ValueError("a select needs 1 to 20 choices")
    if len(set(value)) != len(value):
        raise ValueError("choices must be unique")
    return tuple(value)


def make_field(name: str, label: str, field_type: str, required: bool = False, choices: str = "") -> Field:
    """Build a checked Field; ValueError for a bad name, label, type or choices.

    choices (parsed with parse_choices) is required for "select" and refused otherwise.
    """
    if not FIELD_NAME.fullmatch(name):
        raise ValueError(f"bad field name {name!r}")
    if not label or len(label) > MAX_LABEL:
        raise ValueError("label must be 1 to 80 characters")
    if field_type not in ALLOWED_FIELD_TYPES:
        raise ValueError(f"field type {field_type!r} is not allowed")
    if (field_type == "select") != bool(choices):
        raise ValueError("only select fields have choices")
    return Field(name, label, field_type, required, parse_choices(choices) if choices else ())


def _render_field(field: Field) -> str:
    name, label = html.escape(field.name), html.escape(field.label)
    required = " required" if field.required else ""
    if field.type == "select":
        options = "".join(f'<option value="{html.escape(c)}">{html.escape(c)}</option>' for c in field.choices)
        control = f'<select name="{name}"{required}>{options}</select>'
    elif field.type == "textarea":
        control = f'<textarea name="{name}"{required}></textarea>'
    else:
        control = f'<input type="{field.type}" name="{name}"{required}>'
    return f"<label>{label} {control}</label>"


class Form:
    """One form definition plus the tokens of the sessions it was shown to."""

    def __init__(self, title: str) -> None:
        if not title or len(title) > MAX_LABEL:
            raise ValueError("title must be 1 to 80 characters")
        self.title = title
        self.fields: list[Field] = []
        self._tokens: dict[str, str] = {}

    def _field(self, name: str) -> Field | None:
        return next((f for f in self.fields if f.name == name), None)

    def add(self, field: Field) -> None:
        """Append a field; ValueError for a duplicate name or more than MAX_FIELDS fields."""
        if len(self.fields) >= MAX_FIELDS:
            raise ValueError("form has too many fields")
        if self._field(field.name) is not None:
            raise ValueError(f"duplicate field {field.name!r}")
        self.fields.append(field)

    @classmethod
    def from_json(cls, text: str) -> Form:
        """Build a form from a JSON definition {"title": ..., "fields": [{name, label, type, ...}]}.

        Choices are given as a JSON list. Raises ValueError for text over
        MAX_DEFINITION_BYTES, invalid JSON or any field make_field() refuses.
        """
        if len(text.encode("utf-8")) > MAX_DEFINITION_BYTES:
            raise ValueError("form definition is too large")
        try:
            data = json.loads(text)
            form = cls(data["title"])
            for spec in data["fields"]:
                choices = repr(list(spec.get("choices", []))) if spec.get("choices") else ""
                form.add(make_field(spec["name"], spec["label"], spec["type"], bool(spec.get("required")), choices))
        except (json.JSONDecodeError, KeyError, TypeError, AttributeError) as error:
            raise ValueError(f"bad form definition: {error}") from None
        return form

    def render(self, session_id: str) -> str:
        """Return the form as HTML with a fresh one-time token for session_id."""
        token = secrets.token_urlsafe(FORM_TOKEN_BYTES)
        self._tokens[session_id] = token
        body = "".join(_render_field(field) for field in self.fields)
        return (
            f'<form method="post"><h2>{html.escape(self.title)}</h2>{body}'
            f'<input type="hidden" name="form_token" value="{token}"><button>Send</button></form>'
        )

    def submit(self, session_id: str, token: str, answers: dict[str, str]) -> dict[str, object]:
        """Check a submission and return the cleaned answers (number -> int, checkbox -> bool).

        Raises PermissionError when token is not the one issued to session_id
        (each token works once) and ValueError for unknown fields, missing
        required answers, answers over MAX_ANSWER characters or invalid values.
        """
        expected = self._tokens.get(session_id, "")
        if not expected or not hmac.compare_digest(expected, token):
            raise PermissionError("form token is missing or wrong")
        del self._tokens[session_id]
        unknown = set(answers) - {f.name for f in self.fields}
        if unknown:
            raise ValueError(f"unknown fields {sorted(unknown)}")
        return {f.name: self._clean(f, answers.get(f.name, "")) for f in self.fields}

    def _clean(self, field: Field, raw: str) -> object:
        if len(raw) > MAX_ANSWER:
            raise ValueError(f"{field.name} is too long")
        if field.required and not raw.strip():
            raise ValueError(f"{field.name} is required")
        if field.type == "checkbox":
            return raw in ("on", "true", "1")
        if not raw:
            return None
        if field.type == "number" and not raw.lstrip("-").isdigit():
            raise ValueError(f"{field.name} must be a whole number")
        if field.type == "email" and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", raw):
            raise ValueError(f"{field.name} is not an email address")
        if field.type == "select" and raw not in field.choices:
            raise ValueError(f"{field.name} is not one of the choices")
        return int(raw) if field.type == "number" else raw
