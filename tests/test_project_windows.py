"""The quality agent's file windows: every line is shown once, no window is too long."""

from __future__ import annotations

import textwrap

from refactor_ai.project.review import file_windows


def covered(windows: list[tuple[int, int]]) -> list[int]:
    return [line for begin, end in windows for line in range(begin, end + 1)]


def function(name: str, body_lines: int, indent: str = "") -> str:
    body = "".join(f"{indent}    x{i} = {i}\n" for i in range(body_lines))
    return f"{indent}def {name}():\n{body}{indent}    return 0\n"


def test_a_short_file_is_one_window() -> None:
    lines = (function("a", 3) + "\n" + function("b", 3)).splitlines()
    assert file_windows(lines, 160) == [(1, len(lines))]


def test_every_line_is_covered_once_and_windows_respect_the_limit() -> None:
    source = "\n".join(function(f"f{i}", 25) for i in range(12))
    lines = source.splitlines()
    windows = file_windows(lines, 60)
    assert covered(windows) == list(range(1, len(lines) + 1))
    assert all(end - begin + 1 <= 60 for begin, end in windows)


def test_windows_are_cut_between_top_level_functions() -> None:
    source = "\n".join(function(f"f{i}", 25) for i in range(6))
    lines = source.splitlines()
    starts = {i + 1 for i, line in enumerate(lines) if line.startswith("def ")}
    for begin, _ in file_windows(lines, 60):
        assert begin in starts


def test_a_class_longer_than_the_limit_is_cut_between_its_methods() -> None:
    methods = "\n".join(function(f"m{i}", 20, indent="    ") for i in range(10))
    lines = f"class Big:\n{methods}".splitlines()
    windows = file_windows(lines, 60)
    assert covered(windows) == list(range(1, len(lines) + 1))
    method_starts = {i + 1 for i, line in enumerate(lines) if line.startswith("    def ")}
    assert all(begin in method_starts | {1} for begin, _ in windows)
    assert len(windows) > 1


def test_a_single_function_longer_than_the_limit_is_sliced_without_gaps() -> None:
    lines = function("huge", 150).splitlines()
    windows = file_windows(lines, 60)
    assert covered(windows) == list(range(1, len(lines) + 1))
    assert all(end - begin + 1 <= 60 for begin, end in windows)


def test_decorated_functions_start_at_their_decorator() -> None:
    source = textwrap.dedent(
        """
        import functools

        @functools.cache
        def a():
            return 1
        """
    ).lstrip("\n")
    lines = source.splitlines() + function("b", 70).splitlines()
    windows = file_windows(lines, 40)
    assert covered(windows) == list(range(1, len(lines) + 1))
    assert windows[0][0] == 1


def test_an_empty_file_has_no_windows() -> None:
    assert file_windows([], 160) == []
