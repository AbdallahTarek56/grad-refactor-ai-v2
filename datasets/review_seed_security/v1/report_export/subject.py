"""Sales reports: record sales in SQLite, summarise them and export reports as HTML or CSV.

Sales are stored with integer cents and ISO dates. Reports cover an inclusive date range of
at most MAX_RANGE_DAYS days and either one region or all regions. Exports are written into
the export folder only: a report name may contain subfolders but must stay inside that
folder, and its format must be one of ALLOWED_FORMATS. HTML exports escape every value
that came from the data, and a report keeps at most MAX_ROWS rows.
"""

from __future__ import annotations

import csv
import html
import io
import sqlite3
from dataclasses import dataclass
from datetime import date
from pathlib import Path

MAX_RANGE_DAYS = 366
MAX_ROWS = 500
MAX_LABEL = 60
ALLOWED_FORMATS = ("html", "csv")
COLUMNS = ("Region", "Product", "Units", "Revenue")


@dataclass(frozen=True)
class ReportRow:
    region: str
    product: str
    units: int
    revenue_cents: int

    def revenue_text(self) -> str:
        """Return the revenue as dollars with two decimals and thousands separators."""
        return f"{self.revenue_cents / 100:,.2f}"


def _check_label(value: str, what: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError(f"{what} is required")
    if len(value) > MAX_LABEL:
        raise ValueError(f"{what} is longer than {MAX_LABEL} characters")
    return value


def _check_range(start: date, end: date) -> tuple[str, str]:
    if end < start:
        raise ValueError("end date is before start date")
    if (end - start).days >= MAX_RANGE_DAYS:
        raise ValueError(f"a report covers at most {MAX_RANGE_DAYS} days")
    return start.isoformat(), end.isoformat()


class SalesReports:
    """Sales stored in SQLite, reports written below export_root."""

    def __init__(self, export_root: str | Path, db: str = ":memory:") -> None:
        self.root = Path(export_root).resolve()
        self.conn = sqlite3.connect(db)
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS sales (id INTEGER PRIMARY KEY, region TEXT, product TEXT,"
            " sold_on TEXT, units INTEGER, unit_cents INTEGER)"
        )

    def _path_for(self, name: str) -> Path:
        path = (self.root / name).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError(f"{name!r} is outside the export folder")
        return path

    def record_sale(self, region: str, product: str, sold_on: date, units: int, unit_cents: int) -> int:
        """Store one sale and return its id.

        Region and product must be 1 to MAX_LABEL characters (after stripping), units > 0 and
        unit_cents >= 0, otherwise ValueError.
        """
        region, product = _check_label(region, "region"), _check_label(product, "product")
        if units <= 0:
            raise ValueError("units must be positive")
        if unit_cents < 0:
            raise ValueError("price cannot be negative")
        day = sold_on.isoformat()
        cursor = self.conn.execute(
            "INSERT INTO sales (region, product, sold_on, units, unit_cents) VALUES (?, ?, ?, ?, ?)",
            (region, product, day, units, unit_cents),
        )
        return int(cursor.lastrowid)

    def regions(self) -> list[str]:
        """Return the distinct regions that have sales, sorted."""
        return [row[0] for row in self.conn.execute("SELECT DISTINCT region FROM sales ORDER BY region")]

    def summary(self, start: date, end: date, region: str | None = None) -> list[ReportRow]:
        """Return units and revenue per (region, product) between start and end inclusive.

        With a region only that region is included. Rows are ordered by revenue (highest
        first), then region and product, and cut at MAX_ROWS. A reversed or too long range
        raises ValueError.
        """
        first, last = _check_range(start, end)
        if region is None:
            rows = self.conn.execute(
                "SELECT region, product, SUM(units), SUM(units * unit_cents) FROM sales WHERE sold_on BETWEEN ? AND ? GROUP BY region, product",
                (first, last),
            )
        else:
            rows = self.conn.execute(
                "SELECT region, product, SUM(units), SUM(units * unit_cents) FROM sales WHERE sold_on BETWEEN ? AND ? AND region = ? GROUP BY region, product",
                (first, last, region),
            )
        report = [ReportRow(*row) for row in rows]
        report.sort(key=lambda r: (-r.revenue_cents, r.region, r.product))
        return report[:MAX_ROWS]

    def best_day(self, region: str, start: date, end: date) -> tuple[date, int] | None:
        """Return (day, revenue_cents) of the region's best day in the range, or None without sales."""
        first, last = _check_range(start, end)
        row = self.conn.execute(
            "SELECT sold_on, SUM(units * unit_cents) AS total FROM sales WHERE region = ? AND sold_on BETWEEN ? AND ? GROUP BY sold_on ORDER BY total DESC, sold_on LIMIT 1",
            (region, first, last),
        ).fetchone()
        return None if row is None else (date.fromisoformat(row[0]), row[1])

    def to_html(self, title: str, rows: list[ReportRow]) -> str:
        """Return an HTML table with a caption, one row per ReportRow and a total row; values escaped."""
        head = "".join(f"<th>{name}</th>" for name in COLUMNS)
        body = "".join(
            f"<tr><td>{html.escape(r.region)}</td><td>{html.escape(r.product)}</td>"
            f"<td>{r.units}</td><td>{r.revenue_text()}</td></tr>"
            for r in rows
        )
        total = sum(r.revenue_cents for r in rows) / 100
        footer = f'<tr><td colspan="3">Total</td><td>{total:,.2f}</td></tr>'
        return f"<table><caption>{html.escape(title)}</caption><tr>{head}</tr>{body}{footer}</table>"

    def to_csv(self, rows: list[ReportRow]) -> str:
        """Return the rows as CSV text with a header line; revenue in dollars with two decimals."""
        out = io.StringIO()
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(COLUMNS)
        writer.writerows((r.region, r.product, r.units, f"{r.revenue_cents / 100:.2f}") for r in rows)
        return out.getvalue()

    def export(self, name: str, fmt: str, start: date, end: date, region: str | None = None) -> Path:
        """Write the summary report to name + "." + fmt inside the export folder and return the path.

        A format outside ALLOWED_FORMATS or a name outside the export folder raises
        ValueError; range rules as in summary().
        """
        if fmt not in ALLOWED_FORMATS:
            raise ValueError(f"unknown export format {fmt!r}")
        path = self._path_for(f"{name}.{fmt}")
        rows = self.summary(start, end, region)
        title = f"Sales {start.isoformat()} to {end.isoformat()} ({region or 'all regions'})"
        text = self.to_html(title, rows) if fmt == "html" else self.to_csv(rows)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path
