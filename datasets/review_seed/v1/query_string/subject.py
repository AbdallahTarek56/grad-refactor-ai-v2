"""Building and parsing URL query strings (application/x-www-form-urlencoded)."""

from __future__ import annotations

_UNRESERVED = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_.~")
_HEX = "0123456789ABCDEF"


def encode_component(text: str, plus_for_space: bool = True) -> str:
    """Percent-encode `text` for use as a query key or value.

    Letters, digits and "-_.~" are left alone. A space becomes "+" when
    plus_for_space is True, else "%20". Every other character is encoded as
    its UTF-8 bytes in upper-case "%XX" form ("é" -> "%C3%A9").
    """
    out: list[str] = []
    for char in text:
        if char in _UNRESERVED:
            out.append(char)
        elif char == " " and plus_for_space:
            out.append("+")
        else:
            for byte in char.encode("utf-8"):
                out.append("%" + _HEX[byte >> 4] + _HEX[byte & 0x0F])
    return "".join(out)


def decode_component(text: str) -> str:
    """Reverse encode_component: "+" becomes a space and "%XX" a byte.

    Hex digits may be upper or lower case. The bytes are decoded as UTF-8.
    Raises ValueError for a "%" not followed by two hex digits or for bytes
    that are not valid UTF-8.
    """
    data = bytearray()
    i = 0
    while i < len(text):
        char = text[i]
        if char == "+":
            data.append(0x20)
            i += 1
        elif char == "%":
            pair = text[i + 1 : i + 3]
            if len(pair) != 2:
                raise ValueError(f"truncated escape at {i}")
            try:
                data.append(int(pair, 16))
            except ValueError:
                raise ValueError(f"bad escape %{pair}") from None
            i += 3
        else:
            data.extend(char.encode("utf-8"))
            i += 1
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError("escapes are not valid UTF-8") from None


def _as_text(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def build_query(params: dict[str, object], sort_keys: bool = True) -> str:
    """Turn a dict into "a=1&b=2" (no leading "?").

    None values are skipped. Booleans become "true"/"false". A list or tuple
    value repeats the key once per item in item order, skipping None items.
    Keys are sorted by plain string order when sort_keys is True, otherwise
    dict order is kept. An empty dict gives "".
    """
    keys = sorted(params) if sort_keys else list(params)
    pairs: list[str] = []
    for key in keys:
        value = params[key]
        items = value if isinstance(value, (list, tuple)) else [value]
        for item in items:
            if item is None:
                continue
            pairs.append(encode_component(key) + "=" + encode_component(_as_text(item)))
    return "&".join(pairs)


def parse_query(query: str) -> dict[str, list[str]]:
    """Parse a query string into {key: [values...]}.

    A single leading "?" is ignored. Empty pieces ("a=1&&b=2") are skipped.
    A piece without "=" gets the value "". Only the first "=" splits key and
    value. Keys keep first-seen order and values keep their order.
    """
    if query.startswith("?"):
        query = query[1:]
    result: dict[str, list[str]] = {}
    for piece in query.split("&"):
        if not piece:
            continue
        raw_key, _, raw_value = piece.partition("=")
        key = decode_component(raw_key)
        result.setdefault(key, []).append(decode_component(raw_value))
    return result


class QueryParams:
    """An ordered multi-valued parameter set built from a query string."""

    def __init__(self, query: str = "") -> None:
        self._values = parse_query(query)

    def get(self, key: str, default: str | None = None) -> str | None:
        """Return the first value for `key`, or `default` when it is absent."""
        values = self._values.get(key)
        return values[0] if values else default

    def get_int(self, key: str, default: int, minimum: int | None = None) -> int:
        """Return the first value for `key` as an int, or `default` when absent.

        Raises ValueError when the value is not an integer or when it is
        below `minimum` (the minimum itself is allowed).
        """
        raw = self.get(key)
        if raw is None:
            return default
        number = int(raw)
        if minimum is not None and number < minimum:
            raise ValueError(f"{key} must be >= {minimum}")
        return number

    def add(self, key: str, value: object) -> None:
        """Append one more value for `key` (after any existing values)."""
        self._values.setdefault(key, []).append(_as_text(value))

    def set(self, key: str, value: object) -> None:
        """Replace all values of `key` with the single `value`."""
        self._values[key] = [_as_text(value)]

    def remove(self, key: str) -> int:
        """Delete `key` and return how many values it had (0 if absent)."""
        return len(self._values.pop(key, []))

    def to_string(self) -> str:
        """Encode back to a query string, keeping key order (no leading "?")."""
        return build_query(dict(self._values), sort_keys=False)


def with_query(url: str, params: dict[str, object]) -> str:
    """Return `url` with `params` merged into its query string.

    Existing keys that appear in `params` are replaced; other existing keys
    stay in place and new keys are appended in `params` order. A "#fragment"
    is preserved at the end. If the merged query is empty, no "?" is added.
    """
    base, hash_mark, fragment = url.partition("#")
    path, _, query = base.partition("?")
    current = QueryParams(query)
    for key, value in params.items():
        current.remove(key)
        if value is None:
            continue
        for item in value if isinstance(value, (list, tuple)) else [value]:
            current.add(key, item)
    encoded = current.to_string()
    result = path + ("?" + encoded if encoded else "")
    return result + hash_mark + fragment
