"""Hex/RGB colour conversion and WCAG 2.x contrast checks."""

from __future__ import annotations

from dataclasses import dataclass

_HEX_DIGITS = set("0123456789abcdefABCDEF")


@dataclass(frozen=True)
class RGB:
    """An sRGB colour with integer channels 0-255 (inclusive)."""

    r: int
    g: int
    b: int

    def __post_init__(self) -> None:
        for name, value in (("r", self.r), ("g", self.g), ("b", self.b)):
            if not isinstance(value, int) or isinstance(value, bool):
                raise TypeError(f"{name} must be an int")
            if value < 0 or value > 255:
                raise ValueError(f"{name}={value} is outside 0-255")

    def to_hex(self, upper: bool = False) -> str:
        """Return "#rrggbb" with lower-case digits, or upper-case when `upper` is True."""
        text = f"#{self.r:02x}{self.g:02x}{self.b:02x}"
        return text.upper() if upper else text


def parse_hex(text: str) -> RGB:
    """Parse "#rrggbb", "rrggbb", "#rgb" or "rgb" (any case, spaces stripped).

    The 3-digit form doubles each digit, so "#abc" equals "#aabbcc".
    Raises ValueError for any other length or a non-hex digit.
    """
    digits = text.strip()
    if digits.startswith("#"):
        digits = digits[1:]
    if not digits or any(char not in _HEX_DIGITS for char in digits):
        raise ValueError(f"not a hex colour: {text!r}")
    if len(digits) == 3:
        digits = "".join(char * 2 for char in digits)
    if len(digits) != 6:
        raise ValueError(f"hex colour needs 3 or 6 digits: {text!r}")
    return RGB(int(digits[0:2], 16), int(digits[2:4], 16), int(digits[4:6], 16))


def _linear(channel: int) -> float:
    value = channel / 255
    if value <= 0.03928:
        return value / 12.92
    return ((value + 0.055) / 1.055) ** 2.4


def relative_luminance(color: RGB) -> float:
    """WCAG relative luminance in 0.0 (black) .. 1.0 (white).

    Each channel c = value / 255 is linearised as c / 12.92 when
    c <= 0.03928, else ((c + 0.055) / 1.055) ** 2.4; then
    L = 0.2126 R + 0.7152 G + 0.0722 B.
    """
    return 0.2126 * _linear(color.r) + 0.7152 * _linear(color.g) + 0.0722 * _linear(color.b)


def contrast_ratio(first: RGB, second: RGB) -> float:
    """Return (L_light + 0.05) / (L_dark + 0.05) rounded to 2 decimals.

    The result is the same whichever colour is passed first; it ranges
    from 1.0 (same colour) to 21.0 (black on white).
    """
    a, b = relative_luminance(first), relative_luminance(second)
    lighter, darker = max(a, b), min(a, b)
    return round((lighter + 0.05) / (darker + 0.05), 2)


def wcag_level(ratio: float, large_text: bool = False) -> str:
    """Grade a contrast ratio: "AAA", "AA" or "fail".

    Normal text needs at least 7.0 for AAA and 4.5 for AA; large text needs
    at least 4.5 for AAA and 3.0 for AA. The thresholds are inclusive.
    """
    aaa, aa = (4.5, 3.0) if large_text else (7.0, 4.5)
    if ratio >= aaa:
        return "AAA"
    if ratio >= aa:
        return "AA"
    return "fail"


def mix(first: RGB, second: RGB, weight: float = 0.5) -> RGB:
    """Blend two colours; `weight` is the share of `first` (0.0 .. 1.0 inclusive).

    Each channel is first * weight + second * (1 - weight), rounded with
    round() (ties to even). Raises ValueError for a weight outside 0..1.
    """
    if not 0.0 <= weight <= 1.0:
        raise ValueError("weight must be between 0 and 1")

    def blend(x: int, y: int) -> int:
        return round(x * weight + y * (1 - weight))

    return RGB(blend(first.r, second.r), blend(first.g, second.g), blend(first.b, second.b))


def best_text_color(background: RGB, candidates: list[RGB] | None = None) -> RGB:
    """Return the candidate with the highest contrast against `background`.

    Candidates default to black then white. On equal contrast the earlier
    candidate wins. Raises ValueError for an empty candidate list.
    """
    options = candidates if candidates is not None else [RGB(0, 0, 0), RGB(255, 255, 255)]
    if not options:
        raise ValueError("no candidate colours")
    best = options[0]
    best_ratio = contrast_ratio(background, best)
    for option in options[1:]:
        ratio = contrast_ratio(background, option)
        if ratio > best_ratio:
            best, best_ratio = option, ratio
    return best


def audit_pairs(pairs: list[tuple[str, str]], large_text: bool = False) -> list[tuple[str, str, float, str]]:
    """Check (foreground_hex, background_hex) pairs.

    Returns (fg, bg, ratio, level) for each pair, sorted by ratio ascending
    so the worst pairs come first; equal ratios keep input order. The hex
    strings are returned as given.
    """
    rows = []
    for fg, bg in pairs:
        ratio = contrast_ratio(parse_hex(fg), parse_hex(bg))
        rows.append((fg, bg, ratio, wcag_level(ratio, large_text)))
    rows.sort(key=lambda row: row[2])
    return rows
