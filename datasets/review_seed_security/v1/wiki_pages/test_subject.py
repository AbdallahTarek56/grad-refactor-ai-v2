import json

import pytest

from subject import Wiki, render_body


@pytest.fixture
def wiki():
    w = Wiki()
    w.create("editor", "ana", "home", "Home", "Welcome.\n\nSee [[setup-guide]].")
    return w


def test_create_and_get(wiki):
    page = wiki.get("home")
    assert (page.title, page.editor, page.revision, page.locked) == ("Home", "ana", 1, False)
    assert wiki.exists("home") is True
    assert wiki.exists("nope") is False
    with pytest.raises(KeyError):
        wiki.get("nope")


def test_viewer_cannot_create(wiki):
    with pytest.raises(PermissionError):
        wiki.create("viewer", "bob", "notes", "Notes", "x")
    with pytest.raises(PermissionError):
        wiki.create("guest", "bob", "notes", "Notes", "x")
    assert wiki.exists("notes") is False


def test_field_rules(wiki):
    for slug in ("Home2", "with space", "-lead", "trail-", "a--b", "x" * 61, "../etc"):
        with pytest.raises(ValueError):
            wiki.create("editor", "ana", slug, "T", "b")
    with pytest.raises(ValueError):
        wiki.create("editor", "ana", "t", " ", "b")
    with pytest.raises(ValueError):
        wiki.create("editor", "ana", "t", "x" * 121, "b")
    with pytest.raises(ValueError):
        wiki.create("editor", "ana", "t", "T", "x" * 20_001)
    with pytest.raises(ValueError):
        wiki.create("editor", "ana", "home", "Again", "b")
    assert wiki.create("editor", "ana", "x" * 60, "x" * 120, "x" * 20_000).revision == 1


def test_quotes_are_stored_literally(wiki):
    wiki.create("editor", "O'Brien", "quotes", "x' OR '1'='1", "it's")
    page = wiki.get("quotes")
    assert (page.title, page.editor, page.body) == ("x' OR '1'='1", "O'Brien", "it's")
    with pytest.raises(KeyError):
        wiki.get("x' OR '1'='1")
    with pytest.raises(KeyError):
        wiki.get("' OR 1=1 --")


def test_search(wiki):
    wiki.create("editor", "ana", "setup-guide", "Setup Guide", "")
    wiki.create("editor", "ana", "faq", "FAQ: 100% answers", "")
    assert wiki.search("guide") == ["setup-guide"]
    assert wiki.search("O") == ["home"]
    assert wiki.search("%") == ["faq"]
    assert wiki.search("' OR 1=1 --") == []


def test_edit_bumps_revision(wiki):
    page = wiki.edit("editor", "bob", "home", "Hello", 1)
    assert (page.body, page.editor, page.revision) == ("Hello", "bob", 2)
    with pytest.raises(ValueError):
        wiki.edit("editor", "cy", "home", "Stale", 1)
    assert wiki.get("home").body == "Hello"


def test_viewer_cannot_edit(wiki):
    with pytest.raises(PermissionError):
        wiki.edit("viewer", "bob", "home", "defaced", 1)
    assert wiki.get("home").revision == 1
    with pytest.raises(KeyError):
        wiki.edit("editor", "bob", "missing", "x", 1)


def test_locked_page_only_admin_edits(wiki):
    wiki.set_locked("admin", "home", True)
    with pytest.raises(PermissionError):
        wiki.edit("editor", "bob", "home", "x", 1)
    assert wiki.edit("admin", "root", "home", "admin text", 1).revision == 2
    wiki.set_locked("admin", "home", False)
    assert wiki.edit("editor", "bob", "home", "open again", 2).revision == 3


def test_lock_and_delete_need_admin(wiki):
    with pytest.raises(PermissionError):
        wiki.set_locked("editor", "home", True)
    with pytest.raises(PermissionError):
        wiki.delete("editor", "home")
    assert wiki.get("home").locked is False
    wiki.delete("admin", "home")
    assert wiki.exists("home") is False
    with pytest.raises(KeyError):
        wiki.delete("admin", "home")


def test_render_body_paragraphs_and_links():
    assert render_body("One\ntwo\n\n  \n[[faq]] and [[Bad Link]]") == (
        '<p>One<br>two</p>\n<p><a href="/wiki/faq">faq</a> and [[Bad Link]]</p>'
    )
    assert render_body("") == ""


def test_render_body_escapes_markup():
    out = render_body('<script>alert(1)</script>\n\n"><img src=x onerror=alert(1)>')
    assert "<script>" not in out and "<img" not in out
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in out
    assert "&quot;&gt;&lt;img src=x onerror=alert(1)&gt;" in out


def test_render_page_escapes_title_and_editor(wiki):
    wiki.create("editor", '<b onmouseover="x">', "evil", "<script>alert(1)</script>", "[[home]]")
    out = wiki.render("evil")
    assert out.startswith("<article><h1>&lt;script&gt;alert(1)&lt;/script&gt;</h1>")
    assert "by &lt;b onmouseover=&quot;x&quot;&gt;</footer>" in out
    assert '<a href="/wiki/home">home</a>' in out
    assert "Revision 1" in out


def test_import_json(wiki):
    text = json.dumps([{"slug": "a", "title": "A", "body": "x"}, {"slug": "b", "title": "B", "body": ""}])
    assert wiki.import_json("admin", "bot", text) == 2
    assert wiki.get("b").editor == "bot"
    with pytest.raises(PermissionError):
        wiki.import_json("editor", "bot", json.dumps([{"slug": "c", "title": "C", "body": ""}]))
    assert wiki.exists("c") is False


def test_import_rejects_code_and_bad_json(wiki):
    for text in ("__import__('os').getcwd()", "().__class__", "{'slug': 'a'}", ""):
        with pytest.raises(ValueError):
            wiki.import_json("admin", "bot", text)
    assert wiki.search("") == ["home"]


def test_import_is_all_or_nothing(wiki):
    bad_shapes = [
        {"slug": "a", "title": "A"},
        [{"slug": "a", "title": "A", "body": "x"}, {"slug": "home", "title": "H", "body": "x"}],
        [{"slug": "a", "title": "A", "body": "x"}, {"slug": "a", "title": "A2", "body": "x"}],
        [{"slug": "a", "title": "A", "body": "x"}, {"slug": "B", "title": "B", "body": "x"}],
        [{"slug": "a", "title": "A", "body": 3}],
        ["a"],
        [{"slug": f"p{i}", "title": "P", "body": ""} for i in range(201)],
    ]
    for shape in bad_shapes:
        with pytest.raises(ValueError):
            wiki.import_json("admin", "bot", json.dumps(shape))
    assert wiki.search("") == ["home"]
