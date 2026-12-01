from datetime import datetime, timedelta

import pytest

from subject import Comment, CommentBoard, render_comment

NOW = datetime(2026, 12, 1, 18, 30)


@pytest.fixture
def board():
    b = CommentBoard({"mod"})
    b.post("intro", "ann", "First!", NOW)
    return b


def test_post_and_get(board):
    cid = board.post("intro", "bob", "  Nice article  ", NOW + timedelta(minutes=1))
    assert board.get(cid) == Comment(cid, "intro", "bob", "Nice article", NOW + timedelta(minutes=1), False)


def test_post_validation(board):
    with pytest.raises(ValueError):
        board.post("intro", "bob", "   ", NOW)
    with pytest.raises(ValueError):
        board.post("intro", "bob", "x" * 2001, NOW)
    with pytest.raises(ValueError):
        board.post("intro", "", "hi", NOW)
    with pytest.raises(ValueError):
        board.post("intro", "b" * 41, "hi", NOW)
    assert len(board.get(board.post("intro", "bob", "x" * 2000, NOW)).body) == 2000


def test_quoted_values_round_trip(board):
    cid = board.post("x' OR '1'='1", "O'Brien", "It's 'quoted'", NOW)
    comment = board.get(cid)
    assert (comment.article, comment.author, comment.body) == ("x' OR '1'='1", "O'Brien", "It's 'quoted'")


def test_injection_lookups_find_nothing(board):
    assert board.visible("x' OR '1'='1") == []
    assert board.visible("' OR 1=1 --") == []
    with pytest.raises(KeyError):
        board.get("1 OR 1=1")
    assert len(board.visible("intro")) == 1


def test_edit_by_author_within_window(board):
    board.edit("ann", 1, "First, edited", NOW + timedelta(minutes=10))
    assert board.get(1).body == "First, edited"
    with pytest.raises(PermissionError):
        board.edit("ann", 1, "Too late", NOW + timedelta(minutes=11))
    assert board.get(1).body == "First, edited"


def test_edit_by_others_is_refused(board):
    with pytest.raises(PermissionError):
        board.edit("bob", 1, "Hijacked", NOW)
    with pytest.raises(PermissionError):
        board.edit("mod", 1, "Moderated", NOW)
    assert board.get(1).body == "First!"


def test_report_counts_and_auto_hides(board):
    assert board.report("r1", 1, "spam") == 1
    assert board.report("r1", 1, "abuse") == 1
    assert board.report("r2", 1, "abuse") == 2
    assert board.get(1).hidden is False
    assert board.report("r3", 1, "off-topic") == 3
    assert board.get(1).hidden is True
    assert board.visible("intro") == []


def test_report_reason_must_be_allowed(board):
    with pytest.raises(ValueError):
        board.report("r1", 1, "i just don't like it")
    with pytest.raises(KeyError):
        board.report("r1", 99, "spam")


def test_hide_and_restore_by_moderator(board):
    board.report("r1", 1, "spam")
    board.hide("mod", 1)
    assert [c.id for c in board.queue("mod")] == [1]
    board.restore("mod", 1)
    assert board.get(1).hidden is False
    assert board.queue("mod") == []
    assert board.report("r2", 1, "spam") == 1


def test_non_moderators_cannot_moderate(board):
    board.hide("mod", 1)
    with pytest.raises(PermissionError):
        board.restore("ann", 1)
    with pytest.raises(PermissionError):
        board.queue("ann")
    assert board.get(1).hidden is True
    board.restore("mod", 1)
    with pytest.raises(PermissionError):
        board.hide("bob", 1)
    assert board.get(1).hidden is False


def test_delete_permissions(board):
    other = board.post("intro", "bob", "Hello", NOW)
    with pytest.raises(PermissionError):
        board.delete("bob", 1)
    assert board.get(1).body == "First!"
    board.delete("ann", 1)
    board.delete("mod", other)
    assert board.visible("intro") == []


def test_render_comment_escapes_values():
    comment = Comment(7, "intro", '"><img src=x onerror=alert(1)>', "<script>alert(1)</script>\nbye & thanks", NOW, False)
    out = render_comment(comment)
    assert "<script>" not in out and "<img" not in out
    assert "&quot;&gt;&lt;img src=x onerror=alert(1)&gt;" in out
    assert "&lt;script&gt;alert(1)&lt;/script&gt;<br>bye &amp; thanks" in out
    assert out.startswith('<article id="c7">')


def test_render_article_skips_hidden(board):
    hidden = board.post("intro", "bob", "<b>spam</b>", NOW)
    board.hide("mod", hidden)
    out = board.render_article("intro")
    assert out.startswith('<section class="comments" data-count="1">')
    assert "First!" in out and "spam" not in out


def test_visible_order(board):
    later = board.post("intro", "bob", "Later", NOW + timedelta(minutes=5))
    earlier = board.post("intro", "cat", "Earlier", NOW - timedelta(minutes=5))
    assert [c.id for c in board.visible("intro")] == [earlier, 1, later]
