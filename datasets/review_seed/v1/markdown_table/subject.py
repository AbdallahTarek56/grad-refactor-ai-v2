"""Formatting rows as aligned Markdown (GFM) tables and reading them back."""

from __future__ import annotations

MIN_WIDTH = 3
ALIGNMENTS = ("left", "right", "center")


def cell_text(value: object, precision: int = 2) -> str:
    """Render one value as cell text.

    None -> "", True/False -> "yes"/"no", float -> fixed `precision`
    decimals, everything else -> str(). A "|" is escaped as "\\|" and any
    "\\r\\n", "\\n" or "\\r" is replaced by a single space.
    """
    if value is None:
        text = ""
    elif isinstance(value, bool):
        text = "yes" if value else "no"
    elif isinstance(value, float):
        text = f"{value:.{precision}f}"
    else:
        text = str(value)
    text = text.replace("\r\n", " ").replace("\n", " ").replace("\r", " ")
    return text.replace("|", "\\|")


def pad(text: str, width: int, align: str | None) -> str:
    """Pad `text` with spaces to `width` characters.

    "right" pads on the left, "center" splits the padding and puts the odd
    extra space on the right, "left" or None pads on the right. Text already
    at least `width` long is returned unchanged.
    """
    gap = width - len(text)
    if gap <= 0:
        return text
    if align == "right":
        return " " * gap + text
    if align == "center":
        left = gap // 2
        return " " * left + text + " " * (gap - left)
    return text + " " * gap


def separator(width: int, align: str | None) -> str:
    """Return the dash cell for a column of `width`, for example ":---", "---:", ":--:".

    The result is always exactly `width` characters long. None gives plain dashes.
    """
    if align == "left":
        return ":" + "-" * (width - 1)
    if align == "right":
        return "-" * (width - 1) + ":"
    if align == "center":
        return ":" + "-" * (width - 2) + ":"
    return "-" * width


def format_table(
    headers: list[str],
    rows: list[list[object]],
    aligns: list[str | None] | None = None,
    precision: int = 2,
) -> str:
    """Build a Markdown table with columns padded to equal width.

    Each column is as wide as its longest cell or header, but at least 3.
    Rows shorter than the header are filled with empty cells; a longer row
    raises ValueError. `aligns` gives one of "left", "right", "center" or
    None per column (all None when omitted); a wrong count or unknown name
    raises ValueError. Lines are joined with "\\n" and have no trailing
    newline. An empty header list raises ValueError.
    """
    if not headers:
        raise ValueError("a table needs at least one column")
    count = len(headers)
    aligns = list(aligns) if aligns is not None else [None] * count
    if len(aligns) != count:
        raise ValueError("one alignment per column is required")
    for align in aligns:
        if align is not None and align not in ALIGNMENTS:
            raise ValueError(f"unknown alignment {align!r}")
    body: list[list[str]] = []
    for row in rows:
        if len(row) > count:
            raise ValueError(f"row has {len(row)} cells, table has {count} columns")
        cells = [cell_text(value, precision) for value in row]
        body.append(cells + [""] * (count - len(cells)))
    head = [cell_text(h) for h in headers]
    widths = []
    for index in range(count):
        longest = max([len(head[index])] + [len(cells[index]) for cells in body])
        widths.append(max(MIN_WIDTH, longest))

    def line(cells: list[str]) -> str:
        return "| " + " | ".join(cells) + " |"

    out = [line([pad(head[i], widths[i], aligns[i]) for i in range(count)])]
    out.append(line([separator(widths[i], aligns[i]) for i in range(count)]))
    for cells in body:
        out.append(line([pad(cells[i], widths[i], aligns[i]) for i in range(count)]))
    return "\n".join(out)


def _split_row(line: str) -> list[str]:
    text = line.strip()
    if text.startswith("|"):
        text = text[1:]
    if text.endswith("|") and not text.endswith("\\|"):
        text = text[:-1]
    cells, current, i = [], [], 0
    while i < len(text):
        if text[i] == "\\" and i + 1 < len(text) and text[i + 1] == "|":
            current.append("|")
            i += 2
            continue
        if text[i] == "|":
            cells.append("".join(current).strip())
            current = []
        else:
            current.append(text[i])
        i += 1
    cells.append("".join(current).strip())
    return cells


def parse_alignment(cell: str) -> str | None:
    """Read a separator cell: ":--" left, "--:" right, ":-:" center, "---" None.

    Spaces around the cell are ignored. Raises ValueError unless the cell is
    made of at least one dash with optional colons at the ends.
    """
    text = cell.strip()
    starts, ends = text.startswith(":"), text.endswith(":")
    core = text[1 if starts else 0 : len(text) - (1 if ends else 0)]
    if not core or set(core) != {"-"}:
        raise ValueError(f"bad separator cell {cell!r}")
    if starts and ends:
        return "center"
    if starts:
        return "left"
    if ends:
        return "right"
    return None


def parse_table(text: str) -> tuple[list[str], list[str | None], list[list[str]]]:
    """Parse a Markdown table into (headers, aligns, rows).

    Blank lines are ignored. Cells are stripped and "\\|" is unescaped.
    Raises ValueError when there are fewer than two lines or when a row's
    cell count differs from the header's.
    """
    lines = [line for line in text.splitlines() if line.strip()]
    if len(lines) < 2:
        raise ValueError("a table needs a header and a separator line")
    headers = _split_row(lines[0])
    aligns = [parse_alignment(cell) for cell in _split_row(lines[1])]
    if len(aligns) != len(headers):
        raise ValueError("separator does not match header")
    rows = []
    for line in lines[2:]:
        cells = _split_row(line)
        if len(cells) != len(headers):
            raise ValueError(f"row {line!r} has the wrong number of cells")
        rows.append(cells)
    return headers, aligns, rows
