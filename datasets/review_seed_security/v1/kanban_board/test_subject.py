import pytest

from subject import Card, KanbanStore


@pytest.fixture
def store():
    s = KanbanStore()
    s.create_board("olga", "Launch plan")
    s.add_member(1, "olga", "sami")
    return s


def test_create_board_requires_name():
    s = KanbanStore()
    assert s.create_board("olga", "Ops") == 1
    with pytest.raises(ValueError):
        s.create_board("olga", "   ")


def test_add_and_read_card(store):
    card = store.add_card(1, "sami", "Write copy", description="hero text", colour="amber")
    assert card == Card(1, 1, "sami", "todo", "Write copy", "hero text", "amber")
    assert store.get_card(1, "olga") == card


def test_quotes_are_stored_literally(store):
    store.add_card(1, "sami", "O'Brien review")
    store.add_card(1, "sami", "x' OR '1'='1", description="'); DROP TABLE cards; --")
    titles = [c.title for c in store.cards(1, "olga")]
    assert titles == ["O'Brien review", "x' OR '1'='1"]
    assert store.get_card(2, "sami").description == "'); DROP TABLE cards; --"


def test_injection_in_search_matches_nothing(store):
    store.add_card(1, "sami", "Book venue")
    store.add_card(1, "sami", "Print flyers")
    assert store.search(1, "sami", "x' OR '1'='1") == []
    assert [c.title for c in store.search(1, "sami", "venue")] == ["Book venue"]


def test_unknown_board_or_card(store):
    with pytest.raises(KeyError):
        store.cards(99, "olga")
    with pytest.raises(KeyError):
        store.get_card(99, "olga")


def test_outsider_cannot_read_board(store):
    store.add_card(1, "sami", "Secret roadmap")
    with pytest.raises(PermissionError):
        store.cards(1, "mallory")
    with pytest.raises(PermissionError):
        store.get_card(1, "mallory")
    with pytest.raises(PermissionError):
        store.render_board(1, "mallory")


def test_outsider_cannot_add_or_move(store):
    store.add_card(1, "sami", "Book venue")
    with pytest.raises(PermissionError):
        store.add_card(1, "mallory", "spam")
    with pytest.raises(PermissionError):
        store.move_card(1, "mallory", "done")
    assert [c.title for c in store.cards(1, "olga")] == ["Book venue"]
    assert store.get_card(1, "olga").column == "todo"


def test_only_owner_manages_members(store):
    with pytest.raises(PermissionError):
        store.add_member(1, "sami", "mallory")
    with pytest.raises(PermissionError):
        store.cards(1, "mallory")
    with pytest.raises(PermissionError):
        store.remove_member(1, "sami", "sami")
    store.remove_member(1, "olga", "sami")
    with pytest.raises(PermissionError):
        store.cards(1, "sami")


def test_move_card(store):
    store.add_card(1, "sami", "Book venue")
    store.move_card(1, "olga", "doing")
    assert store.get_card(1, "sami").column == "doing"
    assert [c.title for c in store.cards(1, "sami", "doing")] == ["Book venue"]
    with pytest.raises(ValueError):
        store.move_card(1, "olga", "archive")


def test_delete_by_author_or_owner(store):
    store.add_member(1, "olga", "tara")
    store.add_card(1, "sami", "First")
    store.add_card(1, "tara", "Second")
    with pytest.raises(PermissionError):
        store.delete_card(1, "tara")
    assert len(store.cards(1, "olga")) == 2
    store.delete_card(1, "sami")
    store.delete_card(2, "olga")
    assert store.cards(1, "olga") == []


def test_card_validation(store):
    with pytest.raises(ValueError):
        store.add_card(1, "sami", "")
    with pytest.raises(ValueError):
        store.add_card(1, "sami", "t" * 121)
    with pytest.raises(ValueError):
        store.add_card(1, "sami", "ok", description="d" * 2001)
    with pytest.raises(ValueError):
        store.add_card(1, "sami", "ok", colour="pink")
    with pytest.raises(ValueError):
        store.add_card(1, "sami", "ok", column="later")
    assert store.add_card(1, "sami", "t" * 120).title == "t" * 120


def test_colour_cannot_inject_markup(store):
    with pytest.raises(ValueError):
        store.add_card(1, "sami", "ok", colour='red" onclick="alert(1)')


def test_column_limit(store):
    for i in range(50):
        store.add_card(1, "sami", f"card {i}")
    with pytest.raises(ValueError):
        store.add_card(1, "sami", "one too many")
    assert store.add_card(1, "sami", "elsewhere", column="done").column == "done"


def test_render_board_layout(store):
    store.add_card(1, "sami", "Book venue", colour="green")
    store.move_card(1, "sami", "done")
    page = store.render_board(1, "olga")
    assert page.startswith("<h1>Launch plan</h1>")
    assert '<section class="column-done"><h2>done</h2><ul><li class="card card-green"' in page
    assert '<section class="column-todo"><h2>todo</h2><ul></ul></section>' in page


def test_render_escapes_card_text(store):
    store.add_card(1, "sami", "<script>alert(1)</script>", description='"><img src=x onerror=alert(1)>')
    page = store.render_board(1, "sami")
    assert "<script>" not in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page
    assert "&quot;&gt;&lt;img src=x onerror=alert(1)&gt;" in page


def test_render_escapes_board_name_and_author():
    s = KanbanStore()
    s.create_board('ev"il', "<b>Board</b>")
    s.add_card(1, 'ev"il', "Task")
    page = s.render_board(1, 'ev"il')
    assert "<h1>&lt;b&gt;Board&lt;/b&gt;</h1>" in page
    assert 'title="ev&quot;il"' in page
