from datetime import date

import pytest

from subject import ReportRow, SalesReports

JAN1, JAN31 = date(2026, 1, 1), date(2026, 1, 31)


@pytest.fixture
def rep(tmp_path):
    r = SalesReports(tmp_path / "exports")
    r.record_sale("North", "Tea", date(2026, 1, 5), 10, 250)
    r.record_sale("North", "Tea", date(2026, 1, 6), 4, 250)
    r.record_sale("North", "Coffee", date(2026, 1, 6), 2, 1200)
    r.record_sale("South", "Tea", date(2026, 1, 20), 1, 250)
    r.record_sale("South", "Mugs", date(2026, 2, 1), 3, 900)
    return r


def test_record_sale_ids_and_validation(tmp_path):
    r = SalesReports(tmp_path)
    assert r.record_sale(" East ", "Tea", JAN1, 1, 0) == 1
    assert r.regions() == ["East"]
    for args in (("", "Tea", 1, 100), ("East", "x" * 61, 1, 100), ("East", "Tea", 0, 100), ("East", "Tea", 1, -1)):
        with pytest.raises(ValueError):
            r.record_sale(args[0], args[1], JAN1, args[2], args[3])
    assert r.record_sale("E" * 60, "Tea", JAN1, 1, 1) == 2


def test_summary_all_regions_sorted_by_revenue(rep):
    assert rep.summary(JAN1, JAN31) == [
        ReportRow("North", "Tea", 14, 3500),
        ReportRow("North", "Coffee", 2, 2400),
        ReportRow("South", "Tea", 1, 250),
    ]


def test_summary_one_region_and_inclusive_range(rep):
    assert rep.summary(date(2026, 1, 20), date(2026, 2, 1), "South") == [
        ReportRow("South", "Mugs", 3, 2700),
        ReportRow("South", "Tea", 1, 250),
    ]
    assert rep.summary(date(2026, 1, 6), date(2026, 1, 6), "North") == [
        ReportRow("North", "Coffee", 2, 2400),
        ReportRow("North", "Tea", 4, 1000),
    ]


def test_summary_range_rules(rep):
    with pytest.raises(ValueError):
        rep.summary(JAN31, JAN1)
    with pytest.raises(ValueError):
        rep.summary(JAN1, date(2027, 1, 2))
    assert rep.summary(JAN1, date(2027, 1, 1)) != []


def test_quotes_are_stored_literally(rep):
    rep.record_sale("O'Brien's Corner", "x' OR '1'='1", date(2026, 1, 7), 1, 100)
    assert rep.summary(JAN1, JAN31, "O'Brien's Corner") == [ReportRow("O'Brien's Corner", "x' OR '1'='1", 1, 100)]
    assert "O'Brien's Corner" in rep.regions()


def test_injection_in_region_finds_nothing(rep):
    for region in ("x' OR '1'='1", "' OR 1=1 --", "North' --"):
        assert rep.summary(JAN1, JAN31, region) == []
        assert rep.best_day(region, JAN1, JAN31) is None
    assert len(rep.summary(JAN1, JAN31)) == 3


def test_best_day(rep):
    assert rep.best_day("North", JAN1, JAN31) == (date(2026, 1, 6), 3400)
    assert rep.best_day("North", JAN1, date(2026, 1, 5)) == (date(2026, 1, 5), 2500)
    assert rep.best_day("West", JAN1, JAN31) is None


def test_revenue_text():
    assert ReportRow("a", "b", 1, 123456789).revenue_text() == "1,234,567.89"
    assert ReportRow("a", "b", 1, 5).revenue_text() == "0.05"


def test_to_html_table(rep):
    page = rep.to_html("January", rep.summary(JAN1, JAN31, "South"))
    assert page.startswith("<table><caption>January</caption><tr><th>Region</th>")
    assert "<tr><td>South</td><td>Tea</td><td>1</td><td>2.50</td></tr>" in page
    assert page.endswith('<tr><td colspan="3">Total</td><td>2.50</td></tr></table>')


def test_to_html_escapes_values(rep):
    rows = [ReportRow("<script>alert(1)</script>", '"><img src=x onerror=alert(1)>', 1, 100)]
    page = rep.to_html("<b>Q1</b>", rows)
    assert "<script>" not in page and "<img" not in page and "<b>" not in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page
    assert "&quot;&gt;&lt;img src=x onerror=alert(1)&gt;" in page
    assert "<caption>&lt;b&gt;Q1&lt;/b&gt;</caption>" in page


def test_to_csv(rep):
    rows = [ReportRow("North", 'Tea, "green"', 2, 1050)]
    assert rep.to_csv(rows) == 'Region,Product,Units,Revenue\nNorth,"Tea, ""green""",2,10.50\n'


def test_export_html_and_csv(rep, tmp_path):
    path = rep.export("2026/january", "html", JAN1, JAN31)
    assert path == (tmp_path / "exports" / "2026" / "january.html").resolve()
    assert "<caption>Sales 2026-01-01 to 2026-01-31 (all regions)</caption>" in path.read_text(encoding="utf-8")
    csv_path = rep.export("north", "csv", JAN1, JAN31, "North")
    assert csv_path.read_text(encoding="utf-8").splitlines() == [
        "Region,Product,Units,Revenue",
        "North,Tea,14,35.00",
        "North,Coffee,2,24.00",
    ]


def test_export_rejects_names_outside_folder(rep, tmp_path):
    for name in ("../escape", "sub/../../x", str(tmp_path / "abs")):
        with pytest.raises(ValueError):
            rep.export(name, "csv", JAN1, JAN31)
    assert not (tmp_path / "escape.csv").exists()
    assert not (tmp_path / "abs.csv").exists()


def test_export_format_allow_list(rep, tmp_path):
    for fmt in ("php", "html/../../x", "", "CSV"):
        with pytest.raises(ValueError):
            rep.export("r", fmt, JAN1, JAN31)
    assert not (tmp_path / "exports").exists()


def test_export_checks_range_before_writing(rep, tmp_path):
    with pytest.raises(ValueError):
        rep.export("bad", "html", JAN31, JAN1)
    assert not (tmp_path / "exports" / "bad.html").exists()
