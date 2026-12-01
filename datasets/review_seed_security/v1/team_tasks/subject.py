"""Team task tracker kept in sqlite.

Members have a role, "admin" or "member". Any member can create a task and
becomes its owner. The owner or an admin may reassign, rename or delete a
task; the owner, the assignee or an admin may change its status. Statuses
move through ALLOWED_STATUSES. Titles are 1..MAX_TITLE characters. The board
is rendered as HTML with every user-supplied value escaped.
"""

from __future__ import annotations

import html
import sqlite3
from dataclasses import dataclass
from datetime import date

MAX_TITLE = 120
MAX_NAME = 40
MAX_OPEN_PER_ASSIGNEE = 25
ALLOWED_ROLES = ("admin", "member")
ALLOWED_STATUSES = ("todo", "doing", "done")


@dataclass
class Task:
    id: int
    title: str
    owner: str
    assignee: str | None
    status: str
    due: date


def _clean_title(title: str) -> str:
    title = title.strip()
    if not title:
        raise ValueError("title is empty")
    if len(title) > MAX_TITLE:
        raise ValueError(f"title is longer than {MAX_TITLE} characters")
    return title


class TaskTracker:
    """Members and tasks of one team."""

    def __init__(self, path: str = ":memory:") -> None:
        self.conn = sqlite3.connect(path)
        self.conn.execute("CREATE TABLE members (name TEXT PRIMARY KEY, role TEXT NOT NULL)")
        self.conn.execute(
            "CREATE TABLE tasks (id INTEGER PRIMARY KEY, title TEXT NOT NULL, owner TEXT NOT NULL, "
            "assignee TEXT, status TEXT NOT NULL, due TEXT NOT NULL)"
        )

    def add_member(self, name: str, role: str = "member") -> None:
        """Add a team member with a role from ALLOWED_ROLES.

        Raises ValueError for an empty or too long name, an unknown role or a
        name that is already taken.
        """
        if not name or len(name) > MAX_NAME:
            raise ValueError("member name is empty or too long")
        if role not in ALLOWED_ROLES:
            raise ValueError(f"unknown role {role!r}")
        try:
            self.conn.execute("INSERT INTO members (name, role) VALUES (?, ?)", (name, role))
        except sqlite3.IntegrityError as error:
            raise ValueError(f"{name!r} is already a member") from error
        self.conn.commit()

    def role_of(self, name: str) -> str:
        """Return the member's role; KeyError for someone who is not a member."""
        row = self.conn.execute("SELECT role FROM members WHERE name = ?", (name,)).fetchone()
        if row is None:
            raise KeyError(name)
        return row[0]

    def _is_admin(self, name: str) -> bool:
        row = self.conn.execute("SELECT role FROM members WHERE name = ?", (name,)).fetchone()
        return row is not None and row[0] == "admin"

    def _open_count(self, assignee: str) -> int:
        row = self.conn.execute("SELECT COUNT(*) FROM tasks WHERE assignee = ? AND status != 'done'", (assignee,)).fetchone()
        return row[0]

    def get(self, task_id: int) -> Task:
        """Return the task with this id; KeyError if there is none."""
        row = self.conn.execute("SELECT id, title, owner, assignee, status, due FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if row is None:
            raise KeyError(task_id)
        return Task(row[0], row[1], row[2], row[3], row[4], date.fromisoformat(row[5]))

    def create(self, actor: str, title: str, due: date, assignee: str | None = None) -> int:
        """Create a task owned by actor and return its id.

        Raises KeyError when actor or assignee is not a member and ValueError
        for a bad title or an assignee who already has MAX_OPEN_PER_ASSIGNEE
        open tasks.
        """
        self.role_of(actor)
        title = _clean_title(title)
        if assignee is not None:
            self.role_of(assignee)
            if self._open_count(assignee) >= MAX_OPEN_PER_ASSIGNEE:
                raise ValueError(f"{assignee!r} has too many open tasks")
        cursor = self.conn.execute(
            "INSERT INTO tasks (title, owner, assignee, status, due) VALUES (?, ?, ?, 'todo', ?)",
            (title, actor, assignee, due.isoformat()),
        )
        self.conn.commit()
        return cursor.lastrowid

    def assign(self, actor: str, task_id: int, assignee: str) -> None:
        """Give the task to assignee. Only its owner or an admin may (PermissionError)."""
        task = self.get(task_id)
        if actor != task.owner and not self._is_admin(actor):
            raise PermissionError("only the owner or an admin can reassign a task")
        self.role_of(assignee)
        self.conn.execute("UPDATE tasks SET assignee = ? WHERE id = ?", (assignee, task.id))
        self.conn.commit()

    def rename(self, actor: str, task_id: int, title: str) -> None:
        """Change the title. Only its owner or an admin may (PermissionError); ValueError for a bad title."""
        task = self.get(task_id)
        if actor != task.owner and not self._is_admin(actor):
            raise PermissionError("only the owner or an admin can rename a task")
        title = _clean_title(title)
        self.conn.execute("UPDATE tasks SET title = ? WHERE id = ?", (title, task.id))
        self.conn.commit()

    def set_status(self, actor: str, task_id: int, status: str) -> None:
        """Move the task to status.

        Raises ValueError for a status outside ALLOWED_STATUSES and
        PermissionError unless actor is the owner, the assignee or an admin.
        """
        if status not in ALLOWED_STATUSES:
            raise ValueError(f"unknown status {status!r}")
        task = self.get(task_id)
        if actor not in (task.owner, task.assignee) and not self._is_admin(actor):
            raise PermissionError("only the owner, the assignee or an admin can change the status")
        self.conn.execute("UPDATE tasks SET status = ? WHERE id = ?", (status, task.id))
        self.conn.commit()

    def delete(self, actor: str, task_id: int) -> None:
        """Delete the task. Only its owner or an admin may (PermissionError)."""
        task = self.get(task_id)
        if actor != task.owner and not self._is_admin(actor):
            raise PermissionError("only the owner or an admin can delete a task")
        self.conn.execute("DELETE FROM tasks WHERE id = ?", (task.id,))
        self.conn.commit()

    def tasks_for(self, assignee: str) -> list[Task]:
        """Return the tasks assigned to assignee, earliest due date first."""
        rows = self.conn.execute("SELECT id FROM tasks WHERE assignee = ? ORDER BY due, id", (assignee,)).fetchall()
        return [self.get(row[0]) for row in rows]

    def overdue(self, today: date) -> list[Task]:
        """Return the tasks not done whose due date is before today, oldest first."""
        rows = self.conn.execute("SELECT id FROM tasks WHERE status != 'done' AND due < ? ORDER BY due, id", (today.isoformat(),)).fetchall()
        return [self.get(row[0]) for row in rows]


def render_board(tasks: list[Task]) -> str:
    """Return an HTML list of tasks; titles and names are HTML-escaped."""
    items = []
    for task in tasks:
        who = html.escape(task.assignee) if task.assignee else "unassigned"
        items.append(
            f'<li class="{html.escape(task.status)}">{html.escape(task.title)} '
            f"<span>{who}</span> <time>{task.due.isoformat()}</time></li>"
        )
    return "<ul>" + "".join(items) + "</ul>"
