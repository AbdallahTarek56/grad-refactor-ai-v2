import pytest

from subject import (
    Subnet,
    format_ip,
    is_private,
    mask_to_prefix,
    parse_ip,
    prefix_to_mask,
    smallest_cover,
)


def test_parse_ip():
    assert parse_ip("0.0.0.0") == 0
    assert parse_ip("255.255.255.255") == 2**32 - 1
    assert parse_ip(" 192.168.1.10 ") == 3232235786
    assert parse_ip("1.2.3.4") == 16909060


@pytest.mark.parametrize("bad", ["1.2.3", "1.2.3.4.5", "1.2.3.256", "01.2.3.4", "1..2.3", "1.2.3.-4", "a.b.c.d", ""])
def test_parse_ip_rejects(bad):
    with pytest.raises(ValueError):
        parse_ip(bad)


def test_format_ip():
    assert format_ip(16909060) == "1.2.3.4"
    assert format_ip(0) == "0.0.0.0"
    assert format_ip(2**32 - 1) == "255.255.255.255"
    with pytest.raises(ValueError):
        format_ip(2**32)
    with pytest.raises(ValueError):
        format_ip(-1)


def test_prefix_to_mask():
    assert prefix_to_mask(0) == 0
    assert prefix_to_mask(32) == 0xFFFFFFFF
    assert format_ip(prefix_to_mask(24)) == "255.255.255.0"
    assert format_ip(prefix_to_mask(20)) == "255.255.240.0"
    with pytest.raises(ValueError):
        prefix_to_mask(33)
    with pytest.raises(ValueError):
        prefix_to_mask(-1)


def test_mask_to_prefix():
    assert mask_to_prefix("255.255.255.0") == 24
    assert mask_to_prefix("255.255.255.252") == 30
    assert mask_to_prefix("0.0.0.0") == 0
    with pytest.raises(ValueError):
        mask_to_prefix("255.0.255.0")


def test_subnet_parse_clears_host_bits():
    subnet = Subnet.parse("10.1.2.3/16")
    assert str(subnet) == "10.1.0.0/16"


def test_subnet_parse_strict_and_default_prefix():
    with pytest.raises(ValueError):
        Subnet.parse("10.1.2.3/16", strict=True)
    assert str(Subnet.parse("10.1.0.0/16", strict=True)) == "10.1.0.0/16"
    assert str(Subnet.parse("10.1.2.3")) == "10.1.2.3/32"
    with pytest.raises(ValueError):
        Subnet.parse("10.0.0.0/x")
    with pytest.raises(ValueError):
        Subnet.parse("10.0.0.0/33")


def test_size_broadcast():
    subnet = Subnet.parse("192.168.1.0/24")
    assert subnet.size == 256
    assert format_ip(subnet.broadcast) == "192.168.1.255"
    assert Subnet.parse("0.0.0.0/0").size == 2**32


def test_usable_hosts():
    assert Subnet.parse("10.0.0.0/24").usable_hosts() == 254
    assert Subnet.parse("10.0.0.0/30").usable_hosts() == 2
    assert Subnet.parse("10.0.0.0/31").usable_hosts() == 2
    assert Subnet.parse("10.0.0.0/32").usable_hosts() == 1


def test_host_range():
    assert Subnet.parse("10.0.0.0/29").host_range() == ("10.0.0.1", "10.0.0.6")
    assert Subnet.parse("10.0.0.4/31").host_range() == ("10.0.0.4", "10.0.0.5")
    assert Subnet.parse("10.0.0.9/32").host_range() == ("10.0.0.9", "10.0.0.9")


def test_contains_inclusive_edges():
    subnet = Subnet.parse("10.0.0.0/30")
    assert subnet.contains("10.0.0.0") is True
    assert subnet.contains("10.0.0.3") is True
    assert subnet.contains("10.0.0.4") is False
    assert subnet.contains("9.255.255.255") is False


def test_overlaps():
    big = Subnet.parse("10.0.0.0/8")
    assert big.overlaps(Subnet.parse("10.200.0.0/16")) is True
    assert Subnet.parse("10.200.0.0/16").overlaps(big) is True
    assert Subnet.parse("10.0.0.0/25").overlaps(Subnet.parse("10.0.0.128/25")) is False
    assert Subnet.parse("10.0.0.0/25").overlaps(Subnet.parse("10.0.0.127/32")) is True


def test_split():
    parts = Subnet.parse("10.0.0.0/24").split(26)
    assert [str(p) for p in parts] == ["10.0.0.0/26", "10.0.0.64/26", "10.0.0.128/26", "10.0.0.192/26"]
    assert Subnet.parse("10.0.0.0/24").split(24) == [Subnet.parse("10.0.0.0/24")]
    with pytest.raises(ValueError):
        Subnet.parse("10.0.0.0/24").split(23)
    with pytest.raises(ValueError):
        Subnet.parse("10.0.0.0/24").split(33)


def test_smallest_cover():
    assert str(smallest_cover(["10.0.0.1", "10.0.0.6"])) == "10.0.0.0/29"
    assert str(smallest_cover(["10.0.0.7", "10.0.0.8"])) == "10.0.0.0/28"
    assert str(smallest_cover(["10.0.0.5"])) == "10.0.0.5/32"
    assert str(smallest_cover(["1.0.0.0", "255.0.0.0"])) == "0.0.0.0/0"
    with pytest.raises(ValueError):
        smallest_cover([])


@pytest.mark.parametrize("address,expected", [
    ("10.0.0.1", True), ("172.16.0.0", True), ("172.31.255.255", True), ("172.32.0.0", False),
    ("172.15.255.255", False), ("192.168.5.5", True), ("192.169.0.1", False), ("8.8.8.8", False),
])
def test_is_private(address, expected):
    assert is_private(address) is expected


def test_ip_round_trip():
    for text in ["0.0.0.0", "10.20.30.40", "255.255.255.255", "172.16.254.1"]:
        assert format_ip(parse_ip(text)) == text


def test_overlaps_identical_and_adjacent():
    a = Subnet.parse("192.168.0.0/24")
    assert a.overlaps(Subnet.parse("192.168.0.0/24")) is True
    assert a.overlaps(Subnet.parse("192.168.1.0/24")) is False
    assert a.overlaps(Subnet.parse("192.167.255.255/32")) is False


def test_split_to_host_routes():
    parts = Subnet.parse("10.0.0.4/30").split(32)
    assert [str(p) for p in parts] == ["10.0.0.4/32", "10.0.0.5/32", "10.0.0.6/32", "10.0.0.7/32"]


def test_subnet_equality_and_fields():
    subnet = Subnet.parse("10.0.0.130/25")
    assert subnet == Subnet(parse_ip("10.0.0.128"), 25)
    assert subnet.prefix == 25
