import pytest

from subject import Note, NoteBook


@pytest.fixture
def book():
    b = NoteBook()
    b.create("ana", "Groceries", "milk\neggs")
    b.create("ben", "Ben's plan", "secret")
    return b


def test_create_and_read_own_note(book):
    note = book.read("ana", 1)
    assert note == Note(1, "ana", "Groceries", "milk\neggs")
    assert book.role_of("ana", 1) == "owner"


def test_create_validates_title_and_body(book):
    with pytest.raises(ValueError):
        book.create("ana", "   ")
    with pytest.raises(ValueError):
        book.create("ana", "t" * 121)
    with pytest.raises(ValueError):
        book.create("ana", "ok", "b" * 20_001)


def test_unknown_note(book):
    with pytest.raises(KeyError):
        book.read("ana", 99)


def test_stranger_cannot_read(book):
    with pytest.raises(PermissionError):
        book.read("ana", 2)
    with pytest.raises(PermissionError):
        book.render_html("ana", 2)


def test_viewer_reads_but_cannot_write(book):
    book.share("ana", 1, "cy", "viewer")
    assert book.read("cy", 1).title == "Groceries"
    with pytest.raises(PermissionError):
        book.update_body("cy", 1, "hacked")
    assert book.read("ana", 1).body == "milk\neggs"


def test_editor_can_change_body_but_not_title_or_shares(book):
    book.share("ana", 1, "cy", "editor")
    book.update_body("cy", 1, "bread")
    assert book.read("ana", 1).body == "bread"
    with pytest.raises(PermissionError):
        book.rename("cy", 1, "Mine now")
    with pytest.raises(PermissionError):
        book.share("cy", 1, "dan", "editor")
    with pytest.raises(PermissionError):
        book.delete("cy", 1)
    assert book.read("ana", 1).title == "Groceries"
    assert book.role_of("dan", 1) is None


def test_stranger_cannot_change_or_delete(book):
    with pytest.raises(PermissionError):
        book.update_body("ana", 2, "x")
    with pytest.raises(PermissionError):
        book.delete("ana", 2)
    with pytest.raises(PermissionError):
        book.unshare("ana", 2, "ben")
    with pytest.raises(PermissionError):
        book.shared_with("ana", 2)
    assert book.read("ben", 2).body == "secret"


def test_share_rules(book):
    with pytest.raises(ValueError):
        book.share("ana", 1, "cy", "admin")
    with pytest.raises(ValueError):
        book.share("ana", 1, "ana", "viewer")
    book.share("ana", 1, "cy", "viewer")
    book.share("ana", 1, "cy", "editor")
    assert book.shared_with("ana", 1) == {"cy": "editor"}


def test_share_limit(book):
    for i in range(25):
        book.share("ana", 1, f"user{i:02d}", "viewer")
    with pytest.raises(ValueError):
        book.share("ana", 1, "one_more", "viewer")
    book.share("ana", 1, "user00", "editor")


def test_unshare_removes_access(book):
    book.share("ana", 1, "cy", "viewer")
    assert book.unshare("ana", 1, "cy") is True
    assert book.unshare("ana", 1, "cy") is False
    with pytest.raises(PermissionError):
        book.read("cy", 1)


def test_delete_removes_note_and_shares(book):
    book.share("ana", 1, "cy", "viewer")
    book.delete("ana", 1)
    with pytest.raises(KeyError):
        book.read("ana", 1)
    assert book.visible_to("cy") == []


def test_visible_to(book):
    book.share("ben", 2, "ana", "viewer")
    assert [n.id for n in book.visible_to("ana")] == [1, 2]
    assert [n.id for n in book.visible_to("ben")] == [2]


def test_quotes_are_stored_literally(book):
    note_id = book.create("O'Brien", "x' OR '1'='1", "it's fine")
    note = book.find("O'Brien", "x' OR '1'='1")
    assert note.id == note_id
    assert note.body == "it's fine"


def test_injection_titles_find_nothing(book):
    for title in ("x' OR '1'='1", "' OR 1=1 --", "Groceries' --"):
        with pytest.raises(KeyError):
            book.find("ana", title)
    with pytest.raises(KeyError):
        book.find("' OR 1=1 --", "Groceries")
    assert book.visible_to("' OR '1'='1") == []


def test_render_html_escapes_user_values(book):
    note_id = book.create('"><img src=x onerror=alert(1)>', "<script>alert(1)</script>", "a & b\n\n<b>bold</b>")
    out = book.render_html('"><img src=x onerror=alert(1)>', note_id)
    assert "<script>" not in out and "<img" not in out and "<b>" not in out
    assert "<h1>&lt;script&gt;alert(1)&lt;/script&gt;</h1>" in out
    assert "by &quot;&gt;&lt;img src=x onerror=alert(1)&gt;" in out
    assert out.endswith("<p>a &amp; b</p><p>&lt;b&gt;bold&lt;/b&gt;</p></article>")


def test_render_html_plain(book):
    assert book.render_html("ana", 1) == (
        '<article class="note"><h1>Groceries</h1><p class="by">by ana</p><p>milk</p><p>eggs</p></article>'
    )
