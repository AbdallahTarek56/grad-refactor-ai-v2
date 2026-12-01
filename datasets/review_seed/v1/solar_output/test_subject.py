import pytest

from subject import (
    PanelArray,
    ProductionLog,
    ac_power_w,
    apply_shading,
    cell_temperature,
    clipped_hours,
    daily_energy_kwh,
    peak_hour,
    specific_yield,
    temperature_factor,
)

ARRAY = PanelArray(10, 400)
PROFILE = [(8, 200, 10), (12, 800, 20), (16, 400, 15)]
IDEAL = PanelArray(1, 1000, temp_coeff_pct=0, inverter_efficiency=1.0, inverter_limit_w=500)


def test_rated_w():
    assert ARRAY.rated_w == 4000
    assert PanelArray(3, 350).rated_w == 1050


def test_cell_temperature():
    assert cell_temperature(20, 800) == 45.0
    assert cell_temperature(25, 0) == 25.0
    assert cell_temperature(10, 400) == 22.5
    assert cell_temperature(10, 400, noct=52) == 26.0


def test_temperature_factor_hot_cold_and_reference():
    assert temperature_factor(45, -0.4) == 0.92
    assert temperature_factor(15, -0.4) == 1.04
    assert temperature_factor(25, -0.4) == 1.0
    assert temperature_factor(35, -0.3) == 0.97


def test_temperature_factor_floor_at_zero():
    assert temperature_factor(300, -0.4) == 0.0
    assert temperature_factor(275, -0.4) == 0.0


def test_ac_power_basic():
    assert ac_power_w(ARRAY, 800, 20) == 2826.2
    assert ac_power_w(ARRAY, 1000, 25) == 3360.8
    assert ac_power_w(ARRAY, 0, 20) == 0.0


def test_ac_power_inverter_limit():
    assert ac_power_w(IDEAL, 500, 25) == 500
    assert ac_power_w(IDEAL, 400, 25) == 400
    assert ac_power_w(IDEAL, 900, 25) == 500


def test_ac_power_negative_irradiance():
    with pytest.raises(ValueError):
        ac_power_w(ARRAY, -1, 20)


def test_daily_energy():
    assert daily_energy_kwh(ARRAY, PROFILE) == 5.142
    assert daily_energy_kwh(ARRAY, []) == 0.0


def test_daily_energy_rejects_bad_hours():
    for hours in ([(24, 100, 20)], [(-1, 100, 20)], [(9, 100, 20), (9, 200, 20)]):
        with pytest.raises(ValueError):
            daily_energy_kwh(ARRAY, hours)
    assert daily_energy_kwh(IDEAL, [(0, 100, 25), (23, 100, 25)]) == 0.2


def test_apply_shading_half_open_range():
    shaded = apply_shading(PROFILE, 8, 12, 0.5)
    assert shaded == [(8, 100.0, 10), (12, 800, 20), (16, 400, 15)]
    assert PROFILE[0] == (8, 200, 10)
    assert daily_energy_kwh(ARRAY, shaded) == 4.749


def test_apply_shading_remaining_limits():
    assert apply_shading(PROFILE, 0, 24, 0)[1] == (12, 0, 20)
    assert apply_shading(PROFILE, 0, 24, 1) == PROFILE
    with pytest.raises(ValueError):
        apply_shading(PROFILE, 0, 24, 1.01)
    with pytest.raises(ValueError):
        apply_shading(PROFILE, 0, 24, -0.1)


def test_clipped_hours_strictly_above_limit():
    profile = [(13, 501, 25), (11, 500, 25), (12, 900, 25), (10, 100, 25)]
    assert clipped_hours(IDEAL, profile) == [12, 13]
    assert clipped_hours(ARRAY, profile) == []


def test_clipping_reduces_daily_energy():
    limited = PanelArray(10, 400, inverter_limit_w=2000)
    assert daily_energy_kwh(limited, PROFILE) == 4.316
    assert clipped_hours(limited, PROFILE) == [12]


def test_peak_hour():
    assert peak_hour(ARRAY, PROFILE) == 12
    assert peak_hour(ARRAY, [(9, 500, 25), (7, 500, 25)]) == 7


def test_peak_hour_none():
    assert peak_hour(ARRAY, []) is None
    assert peak_hour(ARRAY, [(5, 0, 10), (20, 0, 10)]) is None


def test_specific_yield():
    assert specific_yield(ARRAY, 6.0) == 1.5
    assert specific_yield(ARRAY, 5.142) == 1.29
    with pytest.raises(ValueError):
        specific_yield(PanelArray(0, 400), 1.0)


def test_production_log_record_percent_and_replace():
    log = ProductionLog()
    assert log.record("2026-05-01", 20, 17) == 85.0
    assert log.record("2026-05-01", 20, 19.5) == 97.5
    assert log.days == {"2026-05-01": (20, 19.5)}
    with pytest.raises(ValueError):
        log.record("2026-05-02", 0, 3)


def test_underperforming_boundary():
    log = ProductionLog()
    log.record("2026-05-03", 10, 8.49)
    log.record("2026-05-01", 10, 8.5)
    log.record("2026-05-02", 10, 2)
    assert log.underperforming() == ["2026-05-02", "2026-05-03"]


def test_underperforming_custom_tolerance():
    log = ProductionLog(tolerance_pct=50)
    log.record("2026-05-01", 10, 5)
    log.record("2026-05-02", 10, 4.9)
    assert log.underperforming() == ["2026-05-02"]


def test_logs_do_not_share_state():
    a, b = ProductionLog(), ProductionLog()
    a.record("2026-05-01", 10, 1)
    assert b.days == {}
    assert b.underperforming() == []
