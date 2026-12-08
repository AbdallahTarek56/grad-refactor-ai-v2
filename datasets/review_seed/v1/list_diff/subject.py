"""Comparing two ordered lists of unique items: added, removed and moved items."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Hashable, Sequence


def _check_unique(items: Sequence[Hashable], label: str) -> None:
    seen: set[Hashable] = set()
    for item in items:
        if item in seen:
            raise ValueError(f"duplicate item {item!r} in {label} list")
        seen.add(item)


def lcs(a: Sequence[Hashable], b: Sequence[Hashable]) -> list[Hashable]:
    """Return a longest common subsequence of `a` and `b` as a list.

    Uses dynamic programming. When several subsequences have the same
    length, ties are broken by preferring to skip an item of `a` before an
    item of `b` while walking forward from the start. Empty input gives [].
    """
    rows, cols = len(a), len(b)
    table = [[0] * (cols + 1) for _ in range(rows + 1)]
    for i in range(rows - 1, -1, -1):
        for j in range(cols - 1, -1, -1):
            if a[i] == b[j]:
                table[i][j] = table[i + 1][j + 1] + 1
            else:
                table[i][j] = max(table[i + 1][j], table[i][j + 1])
    result: list[Hashable] = []
    i = j = 0
    while i < rows and j < cols:
        if a[i] == b[j]:
            result.append(a[i])
            i += 1
            j += 1
        elif table[i + 1][j] >= table[i][j + 1]:
            i += 1
        else:
            j += 1
    return result


@dataclass
class ListDiff:
    """The difference between an old and a new list."""

    added: list[Hashable] = field(default_factory=list)
    removed: list[Hashable] = field(default_factory=list)
    moved: list[Hashable] = field(default_factory=list)
    unchanged: int = 0

    def is_empty(self) -> bool:
        """Return True when nothing was added, removed or moved."""
        return not (self.added or self.removed or self.moved)

    def summary(self) -> str:
        """Return "+A -R ~M =U" with the four counts, e.g. "+1 -0 ~2 =3"."""
        return f"+{len(self.added)} -{len(self.removed)} ~{len(self.moved)} ={self.unchanged}"


def diff_lists(old: Sequence[Hashable], new: Sequence[Hashable]) -> ListDiff:
    """Compare two lists whose items are unique within each list.

    added: items only in `new`, in `new` order. removed: items only in
    `old`, in `old` order. moved: items in both lists that are not part of
    the longest common subsequence of the shared items, in `new` order.
    unchanged: the number of shared items that did not move. Raises
    ValueError when either list has a duplicate.
    """
    _check_unique(old, "old")
    _check_unique(new, "new")
    old_set, new_set = set(old), set(new)
    shared_old = [item for item in old if item in new_set]
    shared_new = [item for item in new if item in old_set]
    stable = set(lcs(shared_old, shared_new))
    return ListDiff(
        added=[item for item in new if item not in old_set],
        removed=[item for item in old if item not in new_set],
        moved=[item for item in shared_new if item not in stable],
        unchanged=len(stable),
    )


def index_changes(old: Sequence[Hashable], new: Sequence[Hashable]) -> list[tuple[Hashable, int, int]]:
    """List (item, old_index, new_index) for shared items whose index changed.

    Indexes are 0-based. The list is sorted by new_index. Items present in
    only one list are ignored. Raises ValueError on duplicates.
    """
    _check_unique(old, "old")
    _check_unique(new, "new")
    positions = {item: index for index, item in enumerate(old)}
    changes = []
    for new_index, item in enumerate(new):
        old_index = positions.get(item)
        if old_index is not None and old_index != new_index:
            changes.append((item, old_index, new_index))
    return changes


def edit_script(old: Sequence[Hashable], new: Sequence[Hashable]) -> list[tuple[str, Hashable]]:
    """Return ("keep" | "delete" | "insert", item) steps that turn `old` into `new`.

    Kept items are a longest common subsequence. Between kept items all
    deletions come before insertions. Applying the script with apply_script
    reproduces `new`.
    """
    end = object()
    script: list[tuple[str, Hashable]] = []
    i = j = 0
    for item in lcs(old, new) + [end]:
        while i < len(old) and (item is end or old[i] != item):
            script.append(("delete", old[i]))
            i += 1
        while j < len(new) and (item is end or new[j] != item):
            script.append(("insert", new[j]))
            j += 1
        if item is not end:
            script.append(("keep", item))
            i += 1
            j += 1
    return script


def apply_script(old: Sequence[Hashable], script: list[tuple[str, Hashable]]) -> list[Hashable]:
    """Run an edit script against `old` and return the resulting list.

    "keep" and "delete" must name the next unread item of `old`; "insert"
    adds its item. Raises ValueError when a step does not match `old`, when
    an unknown operation appears, or when items of `old` are left unread.
    """
    result: list[Hashable] = []
    cursor = 0
    for op, item in script:
        if op == "insert":
            result.append(item)
            continue
        if op not in ("keep", "delete"):
            raise ValueError(f"unknown operation {op!r}")
        if cursor >= len(old) or old[cursor] != item:
            raise ValueError(f"{op} {item!r} does not match the old list")
        if op == "keep":
            result.append(item)
        cursor += 1
    if cursor != len(old):
        raise ValueError("script did not consume the whole old list")
    return result
