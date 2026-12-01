import pytest

from subject import (
    Shipment,
    add_fuel_surcharge,
    band_price,
    chargeable_grams,
    quote_parcel,
    volumetric_grams,
    zone_for,
)

SMALL = (10, 10, 10)


def test_zone_for():
    assert zone_for(" eg ") == "DOMESTIC"
    assert zone_for("sa") == "A"
    assert zone_for("OM") == "A"
    assert zone_for("US") == "REST"
    with pytest.raises(ValueError):
        zone_for("  ")


def test_volumetric_grams_rounds_up():
    assert volumetric_grams(10, 10, 10) == 200
    assert volumetric_grams(10, 10, 11) == 220
    assert volumetric_grams(3, 3, 3) == 6
    assert volumetric_grams(5, 1, 1) == 1


def test_volumetric_grams_rejects_bad_dims():
    with pytest.raises(ValueError):
        volumetric_grams(0, 10, 10)
    with pytest.raises(ValueError):
        volumetric_grams(10, -1, 10)
    with pytest.raises(ValueError):
        volumetric_grams(10, 10, 0)


def test_chargeable_grams_rounding():
    assert chargeable_grams(450, SMALL) == 500
    assert chargeable_grams(500, SMALL) == 500
    assert chargeable_grams(501, SMALL) == 600
    assert chargeable_grams(1, SMALL) == 200


def test_chargeable_uses_volumetric_when_larger():
    assert chargeable_grams(100, (50, 40, 30)) == 12000
    assert chargeable_grams(12001, (50, 40, 30)) == 12100


def test_chargeable_rejects_non_positive():
    with pytest.raises(ValueError):
        chargeable_grams(0, SMALL)
    with pytest.raises(ValueError):
        chargeable_grams(-5, SMALL)


def test_band_limits_inclusive():
    assert band_price("DOMESTIC", 1) == 300
    assert band_price("DOMESTIC", 500) == 300
    assert band_price("DOMESTIC", 501) == 450
    assert band_price("DOMESTIC", 1000) == 450
    assert band_price("DOMESTIC", 1001) == 600
    assert band_price("DOMESTIC", 2000) == 600
    assert band_price("DOMESTIC", 2001) == 900
    assert band_price("DOMESTIC", 5000) == 900


def test_band_extra_per_started_kg():
    assert band_price("DOMESTIC", 5001) == 1000
    assert band_price("DOMESTIC", 6000) == 1000
    assert band_price("DOMESTIC", 6001) == 1100
    assert band_price("A", 7000) == 3100
    assert band_price("REST", 30000) == 19500


def test_band_price_errors():
    with pytest.raises(ValueError):
        band_price("A", 30001)
    with pytest.raises(ValueError):
        band_price("A", 0)
    with pytest.raises(KeyError):
        band_price("MARS", 100)


def test_fuel_surcharge_half_up():
    assert add_fuel_surcharge(1000, "7.5") == 1075
    assert add_fuel_surcharge(1010, "5") == 1061
    assert add_fuel_surcharge(1030, "5") == 1082
    assert add_fuel_surcharge(1009, "5") == 1059
    assert add_fuel_surcharge(1000, "0") == 1000


def test_fuel_surcharge_negative():
    with pytest.raises(ValueError):
        add_fuel_surcharge(1000, "-1")


def test_quote_parcel():
    assert quote_parcel("sa", 1500, SMALL, "10") == 1870
    assert quote_parcel("EG", 450, SMALL) == 300
    assert quote_parcel("FR", 2500, SMALL) == 4500


def test_shipment_totals():
    ship = Shipment(" ae ")
    assert ship.country == "AE"
    assert ship.zone == "A"
    assert ship.add_parcel(400, SMALL) == 400
    assert ship.add_parcel(1150, SMALL) == 1200
    assert ship.add_parcel(900, SMALL) == 900
    assert ship.parcels == [400, 1200, 900]
    assert ship.total_cents() == 3700
    assert ship.consolidated_cents() == 2500


def test_shipment_fuel_applies_per_parcel():
    ship = Shipment("EG", "5")
    ship.add_parcel(510, SMALL)
    ship.add_parcel(510, SMALL)
    assert ship.total_cents() == 2 * 473
    assert ship.consolidated_cents() == 630


def test_shipment_heaviest_first_on_tie():
    ship = Shipment("EG")
    assert ship.heaviest() is None
    ship.add_parcel(300, SMALL)
    ship.add_parcel(1200, SMALL)
    ship.add_parcel(1150, SMALL)
    assert ship.heaviest() == 1
    ship.add_parcel(5000, SMALL)
    assert ship.heaviest() == 3


def test_shipment_parcel_limit():
    ship = Shipment("EG")
    with pytest.raises(ValueError):
        ship.add_parcel(30001, SMALL)
    assert ship.parcels == []
    assert ship.add_parcel(30000, SMALL) == 30000


def test_consolidated_too_heavy():
    ship = Shipment("EG")
    ship.add_parcel(20000, SMALL)
    ship.add_parcel(15000, SMALL)
    assert ship.total_cents() == 2400 + 1900
    with pytest.raises(ValueError):
        ship.consolidated_cents()


def test_empty_shipment_and_isolation():
    a = Shipment("EG")
    b = Shipment("EG")
    assert a.total_cents() == 0
    assert a.consolidated_cents() == 0
    a.add_parcel(100, SMALL)
    assert b.parcels == []
