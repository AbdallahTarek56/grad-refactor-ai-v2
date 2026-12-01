import pytest

from subject import DiskUsage, format_size, parse_size


def test_format_small_bytes():
    assert format_size(0) == "0 B"
    assert format_size(999) == "999 B"
    assert format_size(1023, binary=True) == "1023 B"


def test_format_step_boundary():
    assert format_size(1000) == "1.0 kB"
    assert format_size(1024, binary=True) == "1.0 KiB"
    assert format_size(1000, binary=True) == "1000 B"


def test_format_decimal_units():
    assert format_size(1500) == "1.5 kB"
    assert format_size(2_500_000) == "2.5 MB"
    assert format_size(7 * 10**9) == "7.0 GB"
    assert format_size(10**12) == "1.0 TB"


def test_format_binary_units():
    assert format_size(1536, binary=True) == "1.5 KiB"
    assert format_size(3 * 1024**3, binary=True) == "3.0 GiB"


def test_format_precision():
    assert format_size(1234567, precision=3) == "1.235 MB"
    assert format_size(1234567, precision=0) == "1 MB"


def test_format_rounding_promotes_unit():
    assert format_size(999_960) == "1.0 MB"
    assert format_size(999_940) == "999.9 kB"


def test_format_negative_and_huge():
    assert format_size(-1500) == "-1.5 kB"
    assert format_size(-5) == "-5 B"
    assert format_size(5 * 10**18) == "5000.0 PB"


def test_format_type_errors():
    with pytest.raises(TypeError):
        format_size(1.5)
    with pytest.raises(TypeError):
        format_size(True)


def test_parse_size_units():
    assert parse_size("1.5 MB") == 1_500_000
    assert parse_size("2GiB") == 2 * 1024**3
    assert parse_size("512") == 512
    assert parse_size("10 bytes") == 10
    assert parse_size(" 1 kb ") == 1000
    assert parse_size("1 KiB") == 1024


def test_parse_size_rounds():
    assert parse_size("1.25 kB") == 1250
    assert parse_size("1.5 B") == 2
    assert parse_size("2.5 B") == 2
    assert parse_size("0.5 KiB") == 512


@pytest.mark.parametrize("bad", ["", "MB", "-1 MB", "1.2.3 MB", "5 XB"])
def test_parse_size_rejects(bad):
    with pytest.raises(ValueError):
        parse_size(bad)


def test_round_trip_decimal():
    assert parse_size(format_size(2_500_000)) == 2_500_000


def make_usage():
    usage = DiskUsage()
    usage.add("docs/a.TXT", 300)
    usage.add("docs/b.txt", 200)
    usage.add("img/c.png", 500)
    usage.add("home/.bashrc", 0)
    usage.add("Makefile", 100)
    return usage


def test_total_and_replace():
    usage = make_usage()
    assert usage.total() == 1100
    usage.add("Makefile", 50)
    assert usage.total() == 1050
    assert DiskUsage().total() == 0


def test_add_negative_rejected():
    with pytest.raises(ValueError):
        DiskUsage().add("x", -1)


def test_by_extension():
    assert make_usage().by_extension() == {"txt": 500, "png": 500, "": 100}


def test_extension_windows_path():
    usage = DiskUsage()
    usage.add("C:\\dir.d\\file", 5)
    usage.add("C:\\dir\\x.tar.GZ", 7)
    assert usage.by_extension() == {"": 5, "gz": 7}


def test_largest_order_and_ties():
    usage = make_usage()
    assert usage.largest(3) == [("img/c.png", 500), ("docs/a.TXT", 300), ("docs/b.txt", 200)]
    usage.add("aaa.bin", 500)
    assert usage.largest(2) == [("aaa.bin", 500), ("img/c.png", 500)]
    assert usage.largest(0) == []


def test_share():
    usage = make_usage()
    assert usage.share("img/c.png") == 45.5
    assert usage.share("home/.bashrc") == 0.0
    with pytest.raises(KeyError):
        usage.share("missing")
    empty = DiskUsage()
    empty.add("z", 0)
    assert empty.share("z") == 0.0


def test_report():
    usage = DiskUsage()
    usage.add("small", 10)
    usage.add("big", 2048)
    assert usage.report(binary=True) == ["2.0 KiB  big", "10 B  small", "2.0 KiB  total"]
    assert DiskUsage().report() == ["0 B  total"]


def test_usages_independent():
    first = DiskUsage()
    first.add("a", 1)
    assert DiskUsage().total() == 0
