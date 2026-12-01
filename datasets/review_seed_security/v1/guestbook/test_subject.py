from datetime import datetime, timedelta

import pytest

from subject import Entry, Guestbook, check_website, render_entry

NOW = datetime(2026, 12, 1, 18, 0)


@pytest.fixture
def book():
    return Guestbook({"mod"})


def test_check_website():
    assert check_website("") == ""
    assert check_website("  https://example.org/me ") == "https://example.org/me"
    assert check_website("HTTP://example.org") == "HTTP://example.org"
    for bad in ("javascript:alert(1)", "data:text/html,<b>x</b>", "ftp://example.org",
                "example.org", "https://", "https://" + "a" * 200):
        with pytest.raises(ValueError):
            check_website(bad)


def test_sign_stores_unapproved_entry(book):
    entry_id = book.sign(" Ana ", " Lovely site! ", "10.0.0.1", NOW, "https://ana.example")
    assert entry_id == 1
    [entry] = book.pending("mod")
    assert (entry.name, entry.message, entry.website, entry.approved) == (
        "Ana", "Lovely site!", "https://ana.example", False)
    assert entry.created_at == NOW
    assert book.public_entries() == []


def test_field_limits(book):
    with pytest.raises(ValueError):
        book.sign("  ", "hi", "ip", NOW)
    with pytest.raises(ValueError):
        book.sign("x" * 41, "hi", "ip", NOW)
    with pytest.raises(ValueError):
        book.sign("Ana", "", "ip", NOW)
    with pytest.raises(ValueError):
        book.sign("Ana", "m" * 1001, "ip", NOW)
    with pytest.raises(ValueError):
        book.sign("Ana", "hi", "ip", NOW, "javascript:alert(1)")
    assert book.sign("x" * 40, "m" * 1000, "ip", NOW) == 1


def test_rate_limit_per_ip(book):
    for minute in range(3):
        book.sign("Ana", "hi", "10.0.0.1", NOW + timedelta(minutes=minute))
    with pytest.raises(ValueError):
        book.sign("Ana", "again", "10.0.0.1", NOW + timedelta(minutes=30))
    assert book.sign("Bob", "hi", "10.0.0.2", NOW) == 4
    assert book.recent_count("10.0.0.1", NOW + timedelta(minutes=30)) == 3
    assert book.sign("Ana", "later", "10.0.0.1", NOW + timedelta(hours=1)) == 5


def test_quotes_are_stored_literally(book):
    book.sign("O'Brien", "x' OR '1'='1", "1.2.3.4", NOW)
    [entry] = book.pending("mod")
    assert (entry.name, entry.message) == ("O'Brien", "x' OR '1'='1")
    assert book.recent_count("' OR 1=1 --", NOW) == 0
    assert book.recent_count("1.2.3.4", NOW) == 1


def test_injection_id_finds_nothing(book):
    book.sign("Ana", "hi", "ip", NOW)
    with pytest.raises(KeyError):
        book.delete("mod", "1 OR 1=1")
    assert len(book.pending("mod")) == 1


def test_only_moderators_moderate(book):
    entry_id = book.sign("Ana", "hi", "ip", NOW)
    with pytest.raises(PermissionError):
        book.pending("ana")
    with pytest.raises(PermissionError):
        book.set_approved("ana", entry_id, True)
    with pytest.raises(PermissionError):
        book.delete("ana", entry_id)
    assert book.public_entries() == []
    assert len(book.pending("mod")) == 1


def test_approve_hide_and_delete(book):
    entry_id = book.sign("Ana", "hi", "ip", NOW)
    book.set_approved("mod", entry_id, True)
    assert [e.id for e in book.public_entries()] == [entry_id]
    assert book.pending("mod") == []
    book.set_approved("mod", entry_id, False)
    assert book.public_entries() == []
    book.delete("mod", entry_id)
    assert book.pending("mod") == []
    with pytest.raises(KeyError):
        book.delete("mod", entry_id)
    with pytest.raises(KeyError):
        book.set_approved("mod", 99, True)


def test_public_pages_newest_first(book):
    for i in range(12):
        entry_id = book.sign(f"V{i}", "hi", f"ip{i}", NOW + timedelta(minutes=i))
        book.set_approved("mod", entry_id, True)
    first = book.public_entries(1)
    assert [e.name for e in first] == [f"V{i}" for i in range(11, 1, -1)]
    assert [e.name for e in book.public_entries(2)] == ["V1", "V0"]
    assert book.public_entries(3) == []
    with pytest.raises(ValueError):
        book.public_entries(0)


def test_render_entry_escapes_everything():
    entry = Entry(7, "<script>alert(1)</script>", 'line one\n"><img src=x onerror=alert(1)>',
                  'https://x.example/"onmouseover="alert(1)', NOW, True)
    out = render_entry(entry)
    assert "<script>" not in out and "<img" not in out
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in out
    assert "line one<br>&quot;&gt;&lt;img src=x onerror=alert(1)&gt;" in out
    assert 'href="https://x.example/&quot;onmouseover=&quot;alert(1)"' in out
    assert out.startswith('<li id="entry-7"><b><a href=')
    assert "<time>2026-12-01 18:00</time>" in out


def test_render_entry_without_website():
    out = render_entry(Entry(1, "Ana & Bob", "Hi", "", NOW, True))
    assert out == '<li id="entry-1"><b>Ana &amp; Bob</b> <time>2026-12-01 18:00</time><p>Hi</p></li>'


def test_render_page(book):
    assert book.render_page() == '<p class="empty">No entries yet.</p>'
    entry_id = book.sign("<b>Eve</b>", "<script>alert(1)</script>", "ip", NOW, "https://eve.example")
    book.set_approved("mod", entry_id, True)
    page = book.render_page()
    assert page.startswith('<ul class="guestbook">\n<li id="entry-1">')
    assert '<a href="https://eve.example" rel="nofollow ugc">&lt;b&gt;Eve&lt;/b&gt;</a>' in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page
    assert "<script>" not in page


def test_unapproved_entries_are_not_rendered(book):
    book.sign("Spam", "buy now", "ip", NOW)
    assert book.render_page() == '<p class="empty">No entries yet.</p>'


def test_moderator_set_is_copied():
    mods = {"mod"}
    book = Guestbook(mods)
    mods.add("eve")
    with pytest.raises(PermissionError):
        book.pending("eve")
