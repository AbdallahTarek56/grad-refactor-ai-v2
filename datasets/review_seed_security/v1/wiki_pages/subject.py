"""Team wiki: pages kept in sqlite, edited by role and rendered to HTML.

Roles are "viewer" (read), "editor" (create pages, edit unlocked pages) and
"admin" (also lock, unlock and delete). Slugs are lowercase letters, digits
and dashes, at most MAX_SLUG characters. Titles hold at most MAX_TITLE and
bodies at most MAX_BODY characters. Every edit bumps the revision and
records the editor; an edit based on an older revision is refused. Bodies are
plain text: blank lines separate paragraphs and [[slug]] links to another
page. Rendering escapes every user value. Pages can be imported in bulk from
a JSON export (a list of {"slug", "title", "body"} objects).
"""

from __future__ import annotations

import html
import json
import re
import sqlite3
from dataclasses import dataclass

MAX_SLUG = 60
MAX_TITLE = 120
MAX_BODY = 20_000
MAX_IMPORT = 200
ROLE_RANK = {"viewer": 0, "editor": 1, "admin": 2}
SLUG_PATTERN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
LINK_PATTERN = re.compile(r"\[\[([a-z0-9]+(?:-[a-z0-9]+)*)\]\]")

SCHEMA = """
CREATE TABLE pages (
    slug TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    editor TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 1,
    locked INTEGER NOT NULL DEFAULT 0
);
"""


@dataclass
class Page:
    slug: str
    title: str
    body: str
    editor: str
    revision: int
    locked: bool


def render_body(body: str) -> str:
    """Return body as HTML: escaped <p> paragraphs split on blank lines, [[slug]] as links."""
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", body) if part.strip()]
    out = []
    for part in paragraphs:
        text = html.escape(part).replace("\n", "<br>")
        out.append("<p>" + LINK_PATTERN.sub(r'<a href="/wiki/\1">\1</a>', text) + "</p>")
    return "\n".join(out)


def _require_role(role: str, needed: str) -> None:
    if ROLE_RANK.get(role, -1) < ROLE_RANK[needed]:
        raise PermissionError(f"role {role!r} cannot do this, {needed} needed")


def _check_fields(slug: str, title: str, body: str) -> None:
    if len(slug) > MAX_SLUG or not SLUG_PATTERN.fullmatch(slug):
        raise ValueError(f"invalid slug {slug!r}")
    if not title.strip() or len(title) > MAX_TITLE:
        raise ValueError("title is empty or too long")
    if len(body) > MAX_BODY:
        raise ValueError("body is too long")


def _import_item(item: object) -> tuple[str, str, str]:
    if not isinstance(item, dict):
        raise ValueError("every imported page must be an object")
    fields = (item.get("slug"), item.get("title"), item.get("body"))
    if not all(isinstance(value, str) for value in fields):
        raise ValueError("every page needs string slug, title and body")
    _check_fields(*fields)
    return fields


class Wiki:
    """All pages of one wiki."""

    def __init__(self, path: str = ":memory:") -> None:
        self.conn = sqlite3.connect(path)
        self.conn.executescript(SCHEMA)

    def get(self, slug: str) -> Page:
        """Return the page with this slug, or raise KeyError."""
        row = self.conn.execute(
            "SELECT slug, title, body, editor, revision, locked FROM pages WHERE slug = ?", (slug,)
        ).fetchone()
        if row is None:
            raise KeyError(slug)
        return Page(row[0], row[1], row[2], row[3], row[4], bool(row[5]))

    def exists(self, slug: str) -> bool:
        """Return True when a page with this slug exists."""
        row = self.conn.execute("SELECT 1 FROM pages WHERE slug = ?", (slug,)).fetchone()
        return row is not None

    def create(self, role: str, editor: str, slug: str, title: str, body: str) -> Page:
        """Create a page at revision 1 and return it.

        Raises PermissionError below "editor", ValueError for invalid fields
        and ValueError when the slug is taken.
        """
        _require_role(role, "editor")
        _check_fields(slug, title, body)
        try:
            self.conn.execute(
                "INSERT INTO pages (slug, title, body, editor) VALUES (?, ?, ?, ?)",
                (slug, title, body, editor),
            )
        except sqlite3.IntegrityError as error:
            raise ValueError(f"page {slug!r} already exists") from error
        return self.get(slug)

    def edit(self, role: str, editor: str, slug: str, body: str, base_revision: int) -> Page:
        """Replace the body of a page and return the new revision.

        Raises PermissionError below "editor" or when a non-admin edits a
        locked page, KeyError for an unknown slug, and ValueError when the
        body is too long or base_revision is not the current revision.
        """
        _require_role(role, "editor")
        page = self.get(slug)
        if page.locked and role != "admin":
            raise PermissionError(f"page {slug!r} is locked")
        _check_fields(slug, page.title, body)
        if base_revision != page.revision:
            raise ValueError("the page changed since you opened it")
        revision = page.revision + 1
        self.conn.execute(
            "UPDATE pages SET body = ?, editor = ?, revision = ? WHERE slug = ?",
            (body, editor, revision, slug),
        )
        return self.get(slug)

    def set_locked(self, role: str, slug: str, locked: bool) -> None:
        """Lock or unlock a page. Raises PermissionError unless role is "admin", KeyError for an unknown slug."""
        _require_role(role, "admin")
        self.get(slug)
        flag = int(locked)
        self.conn.execute("UPDATE pages SET locked = ? WHERE slug = ?", (flag, slug))

    def delete(self, role: str, slug: str) -> None:
        """Delete a page. Raises PermissionError unless role is "admin", KeyError for an unknown slug."""
        _require_role(role, "admin")
        self.get(slug)
        self.conn.execute("DELETE FROM pages WHERE slug = ?", (slug,))

    def search(self, term: str) -> list[str]:
        """Return the slugs whose title contains term (case-insensitive), sorted."""
        needle = term.lower()
        rows = self.conn.execute(
            "SELECT slug FROM pages WHERE instr(lower(title), ?) > 0 ORDER BY slug", (needle,)
        ).fetchall()
        return [row[0] for row in rows]

    def render(self, slug: str) -> str:
        """Return the page as an HTML <article> with every user value escaped (KeyError if unknown)."""
        page = self.get(slug)
        title, editor = html.escape(page.title), html.escape(page.editor)
        footer = f"<footer>Revision {page.revision} by {editor}</footer>"
        return f"<article><h1>{title}</h1>\n{render_body(page.body)}\n{footer}</article>"

    def import_json(self, role: str, editor: str, text: str) -> int:
        """Create the pages of a JSON export and return how many were created.

        Raises PermissionError below "admin", ValueError when text is not JSON,
        not a list of at most MAX_IMPORT objects with string slug, title and
        body, or holds an invalid or taken slug (nothing is imported then).
        """
        _require_role(role, "admin")
        try:
            items = json.loads(text)
        except json.JSONDecodeError as error:
            raise ValueError("import is not valid JSON") from error
        if not isinstance(items, list) or len(items) > MAX_IMPORT:
            raise ValueError(f"import must be a list of at most {MAX_IMPORT} pages")
        pages = [_import_item(item) for item in items]
        slugs = [page[0] for page in pages]
        if len(set(slugs)) != len(slugs) or any(self.exists(slug) for slug in slugs):
            raise ValueError("import repeats a slug or holds one that is taken")
        for slug, title, body in pages:
            self.create(role, editor, slug, title, body)
        return len(pages)
