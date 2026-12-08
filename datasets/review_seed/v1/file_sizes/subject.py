"""Human-readable file sizes and a small disk usage tally."""

from __future__ import annotations

DECIMAL_UNITS = ("B", "kB", "MB", "GB", "TB", "PB")
BINARY_UNITS = ("B", "KiB", "MiB", "GiB", "TiB", "PiB")

_MULTIPLIERS = {
    "": 1, "b": 1, "byte": 1, "bytes": 1,
    "k": 1000, "kb": 1000, "m": 1000**2, "mb": 1000**2, "g": 1000**3, "gb": 1000**3,
    "t": 1000**4, "tb": 1000**4, "p": 1000**5, "pb": 1000**5,
    "ki": 1024, "kib": 1024, "mi": 1024**2, "mib": 1024**2, "gi": 1024**3, "gib": 1024**3,
    "ti": 1024**4, "tib": 1024**4, "pi": 1024**5, "pib": 1024**5,
}


def format_size(num_bytes: int, binary: bool = False, precision: int = 1) -> str:
    """Format a byte count, e.g. 1500 -> "1.5 kB" or, binary, 1536 -> "1.5 KiB".

    Decimal steps are 1000 and binary steps 1024. Counts below one step are
    shown as a whole number of bytes ("999 B"). Larger counts use the
    biggest unit whose value is at least 1, with `precision` decimals; if
    rounding would print the step itself (999.96 kB -> "1000.0 kB") the
    next unit is used instead ("1.0 MB"). The sign is kept for negative
    counts. Values beyond PB stay in PB. Raises TypeError for non-int input
    (bool included).
    """
    if not isinstance(num_bytes, int) or isinstance(num_bytes, bool):
        raise TypeError("num_bytes must be an int")
    step = 1024 if binary else 1000
    units = BINARY_UNITS if binary else DECIMAL_UNITS
    sign = "-" if num_bytes < 0 else ""
    size = abs(num_bytes)
    if size < step:
        return f"{sign}{size} B"
    value = float(size)
    index = 0
    while value >= step and index < len(units) - 1:
        value /= step
        index += 1
    if round(value, precision) >= step and index < len(units) - 1:
        value /= step
        index += 1
    return f"{sign}{value:.{precision}f} {units[index]}"


def parse_size(text: str) -> int:
    """Turn "1.5 MB", "2GiB", "512", "10 bytes" into a byte count.

    Units are matched case-insensitively; "k/kb/m/mb/..." are powers of
    1000 and "ki/kib/mi/mib/..." powers of 1024. No unit means bytes.
    The result is rounded to the nearest integer with round(). Raises
    ValueError for a missing or negative number or an unknown unit.
    """
    cleaned = text.strip()
    index = 0
    while index < len(cleaned) and (cleaned[index].isdigit() or cleaned[index] == "."):
        index += 1
    number_text, unit = cleaned[:index], cleaned[index:].strip().lower()
    if not number_text:
        raise ValueError(f"no number in {text!r}")
    try:
        number = float(number_text)
    except ValueError:
        raise ValueError(f"bad number in {text!r}") from None
    if unit not in _MULTIPLIERS:
        raise ValueError(f"unknown unit {unit!r}")
    return round(number * _MULTIPLIERS[unit])


def _extension(path: str) -> str:
    name = path.replace("\\", "/").rsplit("/", 1)[-1]
    if "." not in name.lstrip("."):
        return ""
    return name.rsplit(".", 1)[-1].lower()


class DiskUsage:
    """Collects file sizes by path. Adding the same path again replaces its size."""

    def __init__(self) -> None:
        self._sizes: dict[str, int] = {}

    def add(self, path: str, num_bytes: int) -> None:
        """Record `num_bytes` for `path`; raises ValueError for a negative size."""
        if num_bytes < 0:
            raise ValueError("size must not be negative")
        self._sizes[path] = num_bytes

    def total(self) -> int:
        """Return the sum of all recorded sizes (0 when empty)."""
        return sum(self._sizes.values())

    def by_extension(self) -> dict[str, int]:
        """Total bytes per lower-cased extension; files without one go under "".

        A leading dot does not start an extension, so ".bashrc" has none.
        """
        totals: dict[str, int] = {}
        for path, size in self._sizes.items():
            ext = _extension(path)
            totals[ext] = totals.get(ext, 0) + size
        return totals

    def largest(self, count: int = 3) -> list[tuple[str, int]]:
        """Return up to `count` (path, size) pairs, biggest first, ties by path ascending."""
        rows = sorted(self._sizes.items(), key=lambda item: (-item[1], item[0]))
        return rows[:count]

    def share(self, path: str) -> float:
        """Return the path's percentage of the total, rounded to 1 decimal.

        Returns 0.0 when the total is 0. Raises KeyError for an unknown path.
        """
        size = self._sizes[path]
        grand = self.total()
        if grand == 0:
            return 0.0
        return round(100 * size / grand, 1)

    def report(self, binary: bool = False) -> list[str]:
        """Return "<size>  <path>" lines for every file, biggest first, plus a "total" line."""
        lines = [f"{format_size(size, binary)}  {path}" for path, size in self.largest(len(self._sizes))]
        lines.append(f"{format_size(self.total(), binary)}  total")
        return lines
