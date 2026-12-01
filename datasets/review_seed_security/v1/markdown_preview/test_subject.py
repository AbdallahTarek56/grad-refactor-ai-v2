import hashlib
import hmac
import string

import pytest

from subject import check_preview, new_nonce, render, render_inline, render_page, safe_href, sign_preview

KEY = b"preview-signing-key"


def test_inline_markup():
    assert render_inline("**Save** your *draft* with `ctrl+s`") == (
        "<strong>Save</strong> your <em>draft</em> with <code>ctrl+s</code>"
    )


def test_inline_link():
    assert render_inline("see [the guide](https://help.example/guide)") == (
        'see <a href="https://help.example/guide" rel="nofollow noopener">the guide</a>'
    )


def test_inline_escapes_raw_html():
    assert render_inline("<script>alert(1)</script>") == "&lt;script&gt;alert(1)&lt;/script&gt;"
    assert render_inline('**"><img src=x onerror=alert(1)>**') == (
        "<strong>&quot;&gt;&lt;img src=x onerror=alert(1)&gt;</strong>"
    )
    assert render_inline("`<b>`") == "<code>&lt;b&gt;</code>"


def test_link_label_is_escaped():
    out = render_inline("[<img src=x onerror=alert(1)>](https://ok.example)")
    assert "&lt;img src=x onerror=alert(1)&gt;</a>" in out
    assert "<img" not in out


@pytest.mark.parametrize(
    "url",
    ["javascript:alert(1)", "JaVaScRiPt:alert(1)", " javascript:alert(1)", "java\tscript:alert(1)",
     "data:text/html,<script>alert(1)</script>", "vbscript:msgbox(1)", "file:///etc/passwd"],
)
def test_unsafe_schemes_become_hash(url):
    assert safe_href(url) == "#"


@pytest.mark.parametrize(
    "url", ["https://help.example/a", "http://help.example", "mailto:support@help.example", "/docs/start", "#install", "faq.html"]
)
def test_allowed_and_relative_links_are_kept(url):
    assert safe_href(url) == url


def test_javascript_link_rendered_harmless():
    out = render_inline("[click](javascript:document.location='//evil.example')")
    assert out == '<a href="#" rel="nofollow noopener">click</a>'


def test_href_quotes_are_escaped():
    out = render_inline('[x](https://ok.example/"onmouseover="alert(1))')
    assert 'href="https://ok.example/&quot;onmouseover=&quot;alert(1"' in out


def test_render_blocks():
    source = "# Getting started\n\nInstall the app.\nThen sign in.\n\n- one\n- **two**\n\n#### Deep\nlast line"
    assert render(source) == "\n".join([
        "<h1>Getting started</h1>",
        "<p>Install the app. Then sign in.</p>",
        "<ul><li>one</li><li><strong>two</strong></li></ul>",
        "<h3>Deep</h3>",
        "<p>last line</p>",
    ])


def test_code_fence_is_escaped_not_formatted():
    source = "```\n<script>alert(1)</script>\n**not bold**\n```\nafter"
    assert render(source) == "<pre><code>&lt;script&gt;alert(1)&lt;/script&gt;\n**not bold**</code></pre>\n<p>after</p>"


def test_unclosed_fence_runs_to_end():
    assert render("text\n```\nx < y") == "<p>text</p>\n<pre><code>x &lt; y</code></pre>"


def test_heading_text_is_escaped():
    assert render("## <img src=x onerror=alert(1)>") == "<h2>&lt;img src=x onerror=alert(1)&gt;</h2>"


def test_source_size_limit():
    assert render("a" * 50_000).startswith("<p>")
    with pytest.raises(ValueError):
        render("a" * 50_001)


def test_nonces_are_random():
    nonces = {new_nonce() for _ in range(100)}
    assert len(nonces) == 100
    allowed = set(string.ascii_letters + string.digits + "-_")
    assert all(len(n) == 22 and set(n) <= allowed for n in nonces)


def test_render_page_uses_nonce_and_escapes_title():
    page = render_page("</title><script>alert(1)</script>", "hello", nonce="abc123")
    assert "<title>&lt;/title&gt;&lt;script&gt;alert(1)&lt;/script&gt;</title>" in page
    assert "style-src &#x27;nonce-abc123&#x27;" in page
    assert '<style nonce="abc123">' in page
    assert page.endswith("<body><p>hello</p></body></html>")


def test_render_page_makes_fresh_nonce():
    assert render_page("t", "x") != render_page("t", "x")


def test_sign_preview_matches_hmac():
    expected = hmac.new(KEY, b"art-42:3", hashlib.sha256).hexdigest()
    assert sign_preview(KEY, "art-42", 3) == expected
    with pytest.raises(ValueError):
        sign_preview(b"", "art-42", 3)
    with pytest.raises(ValueError):
        sign_preview(KEY, "", 3)
    with pytest.raises(ValueError):
        sign_preview(KEY, "art-42", -1)


def test_check_preview():
    signature = sign_preview(KEY, "art-42", 3)
    assert check_preview(KEY, "art-42", 3, signature) is True
    assert check_preview(KEY, "art-42", 4, signature) is False
    assert check_preview(KEY, "art-43", 3, signature) is False
    assert check_preview(b"other-key", "art-42", 3, signature) is False
    assert check_preview(KEY, "art-42", 3, "0" * 64) is False
    assert check_preview(KEY, "art-42", 3, "é" * 64) is False
