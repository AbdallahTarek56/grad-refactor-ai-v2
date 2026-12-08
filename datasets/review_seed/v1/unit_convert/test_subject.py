import pytest

from subject import Quantity, UnitError, best_unit, canonical, convert, format_quantity, parse_quantity, total


def test_canonical_aliases_and_case():
    assert canonical(" Feet ") == "ft"
    assert canonical("Ft.") == "ft"
    assert canonical("KG") == "kg"
    assert canonical("lbs") == "lb"
    assert canonical("m") == "m"


def test_canonical_unknown():
    with pytest.raises(UnitError):
        canonical("furlong")
    with pytest.raises(ValueError):
        canonical("")


def test_convert_length():
    assert convert(1, "km", "m") == 1000.0
    assert convert(12, "in", "ft", places=6) == 1.0
    assert convert(1, "mi", "km", places=3) == 1.609
    assert convert(254, "cm", "in", places=6) == 100.0


def test_convert_direction_matters():
    assert convert(100, "cm", "m") == 1.0
    assert convert(100, "m", "cm") == 10000.0


def test_convert_mass():
    assert convert(1, "lb", "g") == 453.59237
    assert convert(16, "oz", "lb", places=6) == 1.0
    assert convert(2.5, "t", "kg") == 2500.0


def test_convert_dimension_mismatch():
    with pytest.raises(UnitError):
        convert(1, "kg", "m")


def test_convert_rounding_places_zero():
    assert convert(1, "ft", "cm", places=0) == 30.0
    assert convert(1, "ft", "cm", places=1) == 30.5


def test_parse_quantity():
    assert parse_quantity("5.5 kg") == (5.5, "kg")
    assert parse_quantity("12ft") == (12.0, "ft")
    assert parse_quantity("-3 Miles") == (-3.0, "mi")
    assert parse_quantity(" 1e3 g ") == (1000.0, "g")


def test_parse_quantity_e_unit_not_exponent():
    with pytest.raises(UnitError):
        parse_quantity("5 em")


def test_parse_quantity_errors():
    with pytest.raises(ValueError):
        parse_quantity("kg")
    with pytest.raises(UnitError):
        parse_quantity("5 parsecs")


def test_format_quantity():
    assert format_quantity(1.5, "kilogram") == "1.5 kg"
    assert format_quantity(2.0, "m") == "2 m"
    assert format_quantity(3.14159, "ft", places=3) == "3.142 ft"
    assert format_quantity(-0.001, "g") == "0 g"
    assert format_quantity(10, "g", places=0) == "10 g"
    assert format_quantity(100.0, "mm") == "100 mm"


def test_best_unit_metric():
    assert best_unit(1500, "m") == (1.5, "km")
    assert best_unit(1000, "m") == (1.0, "km")
    assert best_unit(999, "m") == (999.0, "m")
    assert best_unit(0.5, "mm") == (0.5, "mm")


def test_best_unit_imperial_and_system_switch():
    assert best_unit(36, "in") == (1.0, "yd")
    assert best_unit(35, "in") == (35 / 12, "ft")
    value, unit = best_unit(1, "kg", system="imperial")
    assert unit == "lb"
    assert round(value, 4) == 2.2046


def test_best_unit_negative_and_bad_system():
    assert best_unit(-2000, "g") == (-2.0, "kg")
    with pytest.raises(ValueError):
        best_unit(1, "m", system="nautical")


def test_quantity_normalizes_and_converts():
    q = Quantity(3, "Feet")
    assert q.unit == "ft"
    assert q.to("in", places=6) == Quantity(36.0, "in")


def test_quantity_add_keeps_left_unit():
    left = Quantity(1, "m") + Quantity(50, "cm")
    right = Quantity(50, "cm") + Quantity(1, "m")
    assert left == Quantity(1.5, "m")
    assert right == Quantity(150.0, "cm")


def test_total():
    assert total(["1 kg", "500 g", "250g"], "kg") == 1.75
    assert total([], "kg") == 0.0
    assert total(["1 ft", "1 in"], "cm", places=2) == 33.02
    with pytest.raises(UnitError):
        total(["1 kg", "1 m"], "kg")


def test_canonical_only_one_trailing_dot():
    with pytest.raises(UnitError):
        canonical("ft..")


def test_quantity_to_without_rounding_and_frozen():
    q = Quantity(2, "km").to("m")
    assert q == Quantity(2000.0, "m")
    with pytest.raises(AttributeError):
        q.value = 5
