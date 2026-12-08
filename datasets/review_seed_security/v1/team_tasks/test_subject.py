from datetime import date

import pytest

from subject import Task, TaskTracker, render_board

DUE = date(2026, 12, 10)


@pytest.fixture
def team():
    t = TaskTracker()
    t.add_member("ann")
    t.add_member("bob")
    t.add_member("root", "admin")
    return t


def test_add_member_validation(team):
    assert team.role_of("root") == "admin"
    assert team.role_of("ann") == "member"
    with pytest.raises(ValueError):
        team.add_member("eve", "owner")
    with pytest.raises(ValueError):
        team.add_member("")
    with pytest.raises(ValueError):
        team.add_member("x" * 41)
    with pytest.raises(ValueError):
        team.add_member("ann")
    with pytest.raises(KeyError):
        team.role_of("nobody")


def test_create_and_get(team):
    task_id = team.create("ann", "  Write report  ", DUE, assignee="bob")
    assert team.get(task_id) == Task(task_id, "Write report", "ann", "bob", "todo", DUE)


def test_create_validation(team):
    with pytest.raises(KeyError):
        team.create("stranger", "Task", DUE)
    with pytest.raises(KeyError):
        team.create("ann", "Task", DUE, assignee="stranger")
    with pytest.raises(ValueError):
        team.create("ann", "   ", DUE)
    with pytest.raises(ValueError):
        team.create("ann", "t" * 121, DUE)
    assert team.get(team.create("ann", "t" * 120, DUE)).title == "t" * 120


def test_quoted_titles_round_trip(team):
    a = team.create("ann", "O'Brien's invoice", DUE)
    b = team.create("ann", "x' OR '1'='1", DUE)
    assert team.get(a).title == "O'Brien's invoice"
    assert team.get(b).title == "x' OR '1'='1"


def test_injection_lookups_find_nothing(team):
    team.create("ann", "Task", DUE, assignee="bob")
    assert team.tasks_for("x' OR '1'='1") == []
    assert team.tasks_for("' OR 1=1 --") == []
    with pytest.raises(KeyError):
        team.role_of("x' OR '1'='1")
    with pytest.raises(KeyError):
        team.get("1 OR 1=1")


def test_open_task_limit(team):
    for i in range(25):
        team.create("ann", f"task {i}", DUE, assignee="bob")
    with pytest.raises(ValueError):
        team.create("ann", "one more", DUE, assignee="bob")
    team.set_status("bob", 1, "done")
    team.create("ann", "one more", DUE, assignee="bob")


def test_assign_by_owner_and_admin(team):
    task_id = team.create("ann", "Task", DUE)
    team.assign("ann", task_id, "bob")
    assert team.get(task_id).assignee == "bob"
    team.assign("root", task_id, "ann")
    assert team.get(task_id).assignee == "ann"


def test_assign_by_others_is_refused(team):
    task_id = team.create("ann", "Task", DUE, assignee="bob")
    with pytest.raises(PermissionError):
        team.assign("bob", task_id, "bob")
    with pytest.raises(PermissionError):
        team.assign("stranger", task_id, "bob")
    assert team.get(task_id).assignee == "bob"


def test_rename_permissions(team):
    task_id = team.create("ann", "Old", DUE, assignee="bob")
    with pytest.raises(PermissionError):
        team.rename("bob", task_id, "Hijacked")
    assert team.get(task_id).title == "Old"
    team.rename("root", task_id, "New")
    assert team.get(task_id).title == "New"


def test_set_status_permissions(team):
    task_id = team.create("ann", "Task", DUE, assignee="bob")
    team.set_status("bob", task_id, "doing")
    team.set_status("ann", task_id, "done")
    team.set_status("root", task_id, "todo")
    team.add_member("carl")
    with pytest.raises(PermissionError):
        team.set_status("carl", task_id, "done")
    assert team.get(task_id).status == "todo"


def test_set_status_rejects_unknown_status(team):
    task_id = team.create("ann", "Task", DUE)
    with pytest.raises(ValueError):
        team.set_status("ann", task_id, "archived")
    assert team.get(task_id).status == "todo"


def test_delete_permissions(team):
    task_id = team.create("ann", "Task", DUE, assignee="bob")
    with pytest.raises(PermissionError):
        team.delete("bob", task_id)
    assert team.get(task_id).title == "Task"
    team.delete("root", task_id)
    with pytest.raises(KeyError):
        team.get(task_id)


def test_tasks_for_and_overdue(team):
    late = team.create("ann", "Late", date(2026, 11, 1), assignee="bob")
    soon = team.create("ann", "Soon", date(2026, 12, 2), assignee="bob")
    done = team.create("ann", "Done", date(2026, 10, 1), assignee="bob")
    team.set_status("bob", done, "done")
    assert [t.id for t in team.tasks_for("bob")] == [done, late, soon]
    assert [t.id for t in team.overdue(date(2026, 12, 1))] == [late]


def test_render_board_escapes_values():
    tasks = [
        Task(1, "<script>alert(1)</script>", "ann", '"><img src=x onerror=alert(1)>', "todo", DUE),
        Task(2, "Plain & simple", "ann", None, "done", DUE),
    ]
    out = render_board(tasks)
    assert "<script>" not in out and "<img" not in out
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in out
    assert "&quot;&gt;&lt;img src=x onerror=alert(1)&gt;" in out
    assert "Plain &amp; simple" in out
    assert "<span>unassigned</span>" in out
    assert out.startswith("<ul><li class=\"todo\">") and out.endswith("</li></ul>")
