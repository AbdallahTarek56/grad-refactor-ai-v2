"""Converting lengths and masses between metric and imperial units."""

from __future__ import annotations

from dataclasses import dataclass

# canonical unit -> (dimension, size in the base unit: metre or gram, system)
UNITS: dict[str, tuple[str, float, str]] = {
    "mm": ("length", 0.001, "metric"),
    "cm": ("length", 0.01, "metric"),
    "m": ("length", 1.0, "metric"),
    "km": ("length", 1000.0, "metric"),
    "in": ("length", 0.0254, "imperial"),
    "ft": ("length", 0.3048, "imperial"),
    "yd": ("length", 0.9144, "imperial"),
    "mi": ("length", 1609.344, "imperial"),
    "mg": ("mass", 0.001, "metric"),
    "g": ("mass", 1.0, "metric"),
    "kg": ("mass", 1000.0, "metric"),
    "t": ("mass", 1_000_000.0, "metric"),
    "oz": ("mass", 28.349523125, "imperial"),
    "lb": ("mass", 453.59237, "imperial"),
}

ALIASES = {
    "meter": "m", "meters": "m", "metre": "m", "metres": "m",
    "kilometer": "km", "kilometers": "km", "inch": "in", "inches": "in",
    "foot": "ft", "feet": "ft", "yard": "yd", "yards": "yd", "mile": "mi", "miles": "mi",
    "gram": "g", "grams": "g", "kilogram": "kg", "kilograms": "kg", "kgs": "kg",
    "tonne": "t", "tonnes": "t", "ounce": "oz", "ounces": "oz",
    "pound": "lb", "pounds": "lb", "lbs": "lb",
}


class UnitError(ValueError):
    """Unknown unit or a conversion between different dimensions."""


def canonical(unit: str) -> str:
    """Return the canonical symbol for a unit name or alias.

    Matching ignores case and surrounding spaces, and one trailing "." is
    dropped ("Ft." -> "ft"). Raises UnitError for an unknown unit.
    """
    key = unit.strip().lower()
    if key.endswith("."):
        key = key[:-1]
    key = ALIASES.get(key, key)
    if key not in UNITS:
        raise UnitError(f"unknown unit {unit!r}")
    return key


def convert(value: float, from_unit: str, to_unit: str, places: int | None = None) -> float:
    """Convert `value` from one unit to another of the same dimension.

    The value is scaled through the base unit (metre or gram). When
    `places` is given the result is passed through round(result, places).
    Raises UnitError for unknown units or when the dimensions differ.
    """
    src, dst = canonical(from_unit), canonical(to_unit)
    src_dim, src_size, _ = UNITS[src]
    dst_dim, dst_size, _ = UNITS[dst]
    if src_dim != dst_dim:
        raise UnitError(f"cannot convert {src_dim} to {dst_dim}")
    result = value * src_size / dst_size
    return result if places is None else round(result, places)


def parse_quantity(text: str) -> tuple[float, str]:
    """Split text such as "5.5 kg", "12ft" or "-3 Miles" into (number, canonical unit).

    Spaces between the number and the unit are optional. Raises ValueError
    when no number is found and UnitError for an unknown unit.
    """
    cleaned = text.strip()
    index = 0
    while index < len(cleaned) and (cleaned[index].isdigit() or cleaned[index] in "+-.eE"):
        if cleaned[index] in "eE" and (index == 0 or not cleaned[index - 1].isdigit()):
            break
        index += 1
    number_text, unit_text = cleaned[:index], cleaned[index:]
    try:
        number = float(number_text)
    except ValueError:
        raise ValueError(f"no number in {text!r}") from None
    return number, canonical(unit_text)


def format_quantity(value: float, unit: str, places: int = 2) -> str:
    """Format as "<number> <unit>" rounded to `places` decimals.

    Trailing zeros and a trailing "." are removed, so 1.50 gives "1.5" and
    2.00 gives "2". Negative zero prints as "0".
    """
    text = f"{round(value, places):.{places}f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    if text == "-0":
        text = "0"
    return f"{text} {canonical(unit)}"


def best_unit(value: float, unit: str, system: str | None = None) -> tuple[float, str]:
    """Re-express a quantity in the largest unit in which its size is at least 1.

    Only units of the same dimension in `system` ("metric" or "imperial";
    defaults to the system of `unit`) are considered. If the quantity is
    smaller than one of the smallest unit, that smallest unit is used. The
    sign is ignored when choosing. Raises ValueError for an unknown system.
    """
    src = canonical(unit)
    dimension, size, own_system = UNITS[src]
    system = system or own_system
    if system not in ("metric", "imperial"):
        raise ValueError(f"unknown system {system!r}")
    choices = sorted(
        (u for u, (dim, _, sys_) in UNITS.items() if dim == dimension and sys_ == system),
        key=lambda u: UNITS[u][1],
    )
    base_value = abs(value) * size
    chosen = choices[0]
    for candidate in choices:
        if base_value >= UNITS[candidate][1]:
            chosen = candidate
    return convert(value, src, chosen), chosen


@dataclass(frozen=True)
class Quantity:
    """A value with a unit; arithmetic keeps the left-hand unit."""

    value: float
    unit: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "unit", canonical(self.unit))

    def to(self, unit: str, places: int | None = None) -> "Quantity":
        """Return the same amount expressed in `unit` (see convert for rounding)."""
        return Quantity(convert(self.value, self.unit, unit, places), unit)

    def __add__(self, other: "Quantity") -> "Quantity":
        return Quantity(self.value + convert(other.value, other.unit, self.unit), self.unit)


def total(quantities: list[str], unit: str, places: int = 3) -> float:
    """Parse each quantity string, convert to `unit` and return the rounded sum.

    An empty list gives 0.0. Mixing dimensions raises UnitError.
    """
    running = 0.0
    for text in quantities:
        number, source = parse_quantity(text)
        running += convert(number, source, unit)
    return round(running, places)
