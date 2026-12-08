"""Markdown preview for a help-centre editor: a small markdown subset rendered to HTML.

Rules of the application:
- Supported blocks: "#", "##" and "###" headings, "- " bullet lists, "```" code fences
  and paragraphs separated by blank lines. Inline: **bold**, *italic*, `code` and
  [label](url) links. Anything else is shown as plain text.
- Every piece of user text goes through html.escape, so raw HTML in the source is shown,
  never run.
- Link targets keep their scheme only when it is in ALLOWED_SCHEMES; relative links and
  "#anchors" are kept; anything else (javascript:, data:, vbscript:, ...) becomes
  SAFE_HREF. Links get rel="nofollow noopener".
- A source text may hold at most MAX_SOURCE_CHARS characters.
- The preview page carries a per-render CSP nonce, and preview links shared with
  reviewers are signed with HMAC-SHA256 and checked in constant time.
"""

from __future__ import annotations

import hashlib
import hmac
import html
import re
import secrets
from urllib.parse import urlsplit

MAX_SOURCE_CHARS = 50_000
MAX_HEADING_LEVEL = 3
NONCE_BYTES = 16
SAFE_HREF = "#"
FENCE = "```"
ALLOWED_SCHEMES = frozenset({"http", "https", "mailto"})
INLINE = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)|\*\*(.+?)\*\*|`([^`]+)`|\*(.+?)\*")
HEADING = re.compile(r"^(#{1,6}) +(.*)$")


def safe_href(url: str) -> str:
    """Return url when its scheme is allowed (or it has none), otherwise SAFE_HREF."""
    parts = urlsplit(url.strip())
    if parts.scheme and parts.scheme.lower() not in ALLOWED_SCHEMES:
        return SAFE_HREF
    return url.strip()


def render_inline(text: str) -> str:
    """Render the inline markup of one line of text to HTML, escaping every text part."""
    out = []
    pos = 0
    for match in INLINE.finditer(text):
        out.append(html.escape(text[pos:match.start()]))
        label, url, bold, code, italic = match.groups()
        if label is not None:
            href = html.escape(safe_href(url), quote=True)
            out.append(f'<a href="{href}" rel="nofollow noopener">{html.escape(label)}</a>')
        elif bold is not None:
            out.append(f"<strong>{html.escape(bold)}</strong>")
        elif code is not None:
            out.append(f"<code>{html.escape(code)}</code>")
        else:
            out.append(f"<em>{html.escape(italic)}</em>")
        pos = match.end()
    out.append(html.escape(text[pos:]))
    return "".join(out)


def _code_block(lines: list[str]) -> str:
    return "<pre><code>" + html.escape("\n".join(lines)) + "</code></pre>"


def _flush_paragraph(lines: list[str], out: list[str]) -> None:
    if lines:
        out.append("<p>" + " ".join(render_inline(line) for line in lines) + "</p>")
        lines.clear()


def _flush_list(items: list[str], out: list[str]) -> None:
    if items:
        out.append("<ul>" + "".join(f"<li>{render_inline(item)}</li>" for item in items) + "</ul>")
        items.clear()


def render(source: str) -> str:
    """Render markdown source to an HTML fragment, one block per line.

    Raises ValueError when source is longer than MAX_SOURCE_CHARS. Headings deeper
    than MAX_HEADING_LEVEL are rendered as that level. An unclosed code fence runs
    to the end of the text.
    """
    if len(source) > MAX_SOURCE_CHARS:
        raise ValueError(f"source is longer than {MAX_SOURCE_CHARS} characters")
    out: list[str] = []
    paragraph: list[str] = []
    items: list[str] = []
    code: list[str] | None = None
    for line in source.splitlines():
        stripped = line.strip()
        if code is not None:
            if stripped == FENCE:
                out.append(_code_block(code))
                code = None
            else:
                code.append(line)
            continue
        if line.startswith("- "):
            _flush_paragraph(paragraph, out)
            items.append(line[2:])
            continue
        _flush_list(items, out)
        heading = HEADING.match(line)
        if stripped and stripped != FENCE and not heading:
            paragraph.append(stripped)
            continue
        _flush_paragraph(paragraph, out)
        if stripped == FENCE:
            code = []
        elif heading:
            level = min(len(heading.group(1)), MAX_HEADING_LEVEL)
            out.append(f"<h{level}>{render_inline(heading.group(2))}</h{level}>")
    _flush_paragraph(paragraph, out)
    _flush_list(items, out)
    if code is not None:
        out.append(_code_block(code))
    return "\n".join(out)


def new_nonce() -> str:
    """Return a fresh URL-safe CSP nonce of NONCE_BYTES random bytes."""
    return secrets.token_urlsafe(NONCE_BYTES)


def render_page(title: str, source: str, nonce: str | None = None) -> str:
    """Return a full preview page: escaped title, CSP header meta with a nonce, rendered body.

    A new nonce is made when none is given. Raises ValueError like render().
    """
    nonce = nonce or new_nonce()
    csp = f"default-src 'none'; style-src 'nonce-{nonce}'; img-src https:"
    return (
        f'<!doctype html><html><head><meta http-equiv="Content-Security-Policy" content="{html.escape(csp)}">'
        f"<title>{html.escape(title)}</title>"
        f'<style nonce="{html.escape(nonce)}">body{{font-family:sans-serif}}</style></head>'
        f"<body>{render(source)}</body></html>"
    )


def sign_preview(key: bytes, article_id: str, version: int) -> str:
    """Return the hex HMAC-SHA256 signature of "<article_id>:<version>" for a shared preview link.

    Raises ValueError for an empty key or article id, or a negative version.
    """
    if not key:
        raise ValueError("signing key is required")
    if not article_id or version < 0:
        raise ValueError("article id and a non-negative version are required")
    message = f"{article_id}:{version}".encode("utf-8")
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def check_preview(key: bytes, article_id: str, version: int, signature: str) -> bool:
    """Return True when signature is the valid signature for this article version.

    A signature that is not plain ASCII is simply wrong (False).
    """
    if not signature.isascii():
        return False
    return hmac.compare_digest(sign_preview(key, article_id, version), signature)
