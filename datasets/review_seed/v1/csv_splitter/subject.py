"""Splitting and joining single CSV lines with quoted fields.

Quoting follows RFC 4180: a field may be wrapped in quotes, a quote inside a
quoted field is written twice, and delimiters inside quotes are literal.
"""

from __future__ import annotations


def _check_dialect(delimiter: str, quote: str) -> None:
    if len(delimiter) != 1 or len(quote) != 1:
        raise ValueError("delimiter and quote must be single characters")
    if delimiter == quote:
        raise ValueError("delimiter and quote must differ")


def split_line(line: str, delimiter: str = ",", quote: str = '"') -> list[str]:
    """Split one CSV line into fields.

    Unquoted fields are returned exactly as written, spaces included. A field
    that starts with `quote` runs to the matching closing quote; a doubled
    quote inside it stands for one quote character. An empty line gives [""]
    and a trailing delimiter gives a final empty field. Raises ValueError for
    an unterminated quoted field, for text between a closing quote and the
    next delimiter, or for a bad delimiter/quote pair.
    """
    _check_dialect(delimiter, quote)
    fields: list[str] = []
    current: list[str] = []
    i = 0
    n = len(line)
    while True:
        if i < n and line[i] == quote:
            i += 1
            while True:
                if i >= n:
                    raise ValueError("unterminated quoted field")
                if line[i] == quote:
                    if i + 1 < n and line[i + 1] == quote:
                        current.append(quote)
                        i += 2
                        continue
                    i += 1
                    break
                current.append(line[i])
                i += 1
            if i < n and line[i] != delimiter:
                raise ValueError(f"unexpected character after quote at {i}")
        else:
            while i < n and line[i] != delimiter:
                current.append(line[i])
                i += 1
        fields.append("".join(current))
        current = []
        if i >= n:
            return fields
        i += 1  # skip the delimiter


def needs_quotes(field: str, delimiter: str = ",", quote: str = '"') -> bool:
    """Return True when `field` must be quoted to survive a round trip.

    That is when it contains the delimiter, the quote, a "\\n" or "\\r", or
    starts or ends with a space. The empty string does not need quotes.
    """
    if not field:
        return False
    if delimiter in field or quote in field or "\n" in field or "\r" in field:
        return True
    return field[0] == " " or field[-1] == " "


def join_fields(fields: list[object], delimiter: str = ",", quote: str = '"') -> str:
    """Join values into one CSV line, quoting only the fields that need it.

    None becomes an empty field; other values are converted with str().
    Quotes inside a quoted field are doubled. An empty list gives "".
    """
    _check_dialect(delimiter, quote)
    parts: list[str] = []
    for value in fields:
        text = "" if value is None else str(value)
        if needs_quotes(text, delimiter, quote):
            text = quote + text.replace(quote, quote + quote) + quote
        parts.append(text)
    return delimiter.join(parts)


def sniff_delimiter(line: str, candidates: str = ",;\t|", quote: str = '"') -> str:
    """Guess the delimiter as the candidate seen most often outside quotes.

    Ties go to the candidate listed first in `candidates`. When no candidate
    appears at all, "," is returned.
    """
    counts = {c: 0 for c in candidates}
    inside = False
    for char in line:
        if char == quote:
            inside = not inside
        elif not inside and char in counts:
            counts[char] += 1
    best, best_count = ",", 0
    for candidate in candidates:
        if counts[candidate] > best_count:
            best, best_count = candidate, counts[candidate]
    return best


class CsvTable:
    """Rows parsed from lines whose first non-blank line is the header.

    Header names are stripped of surrounding spaces. Blank lines (empty or
    only whitespace) are skipped and counted in `blank_lines`.
    """

    def __init__(self, lines: list[str], delimiter: str = ",") -> None:
        self.delimiter = delimiter
        self.header: list[str] = []
        self.rows: list[dict[str, str]] = []
        self.blank_lines = 0
        for number, line in enumerate(lines, start=1):
            if not line.strip():
                self.blank_lines += 1
                continue
            fields = split_line(line, delimiter)
            if not self.header:
                self.header = [name.strip() for name in fields]
                if len(set(self.header)) != len(self.header):
                    raise ValueError("duplicate column names")
                continue
            if len(fields) != len(self.header):
                raise ValueError(f"line {number}: expected {len(self.header)} fields, got {len(fields)}")
            self.rows.append(dict(zip(self.header, fields)))

    def column(self, name: str) -> list[str]:
        """Return every row's value for column `name`; KeyError if it is not a column."""
        if name not in self.header:
            raise KeyError(name)
        return [row[name] for row in self.rows]

    def where(self, name: str, value: str, ignore_case: bool = False) -> list[dict[str, str]]:
        """Return rows whose `name` field equals `value`, in file order.

        With ignore_case the comparison uses str.casefold(). KeyError for an
        unknown column.
        """
        if name not in self.header:
            raise KeyError(name)
        if ignore_case:
            wanted = value.casefold()
            return [row for row in self.rows if row[name].casefold() == wanted]
        return [row for row in self.rows if row[name] == value]
