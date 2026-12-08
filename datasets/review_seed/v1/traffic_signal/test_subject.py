import pytest

from subject import Phase, SignalPlan, parse_plan, yellow_duration


def plan(offset=0):
    return parse_plan("NS:30/4/2, EW:25/4/1", offset)


def test_yellow_duration_rounds_up_to_half_second():
    assert yellow_duration(50) == 3.5
    assert yellow_duration(72) == 4.5
    assert yellow_duration(90) == 5.5


def test_yellow_duration_exact_half_not_bumped():
    assert yellow_duration(54) == 3.5
    assert yellow_duration(55) == 4.0


def test_yellow_duration_clamped():
    assert yellow_duration(30) == 3.0
    assert yellow_duration(120) == 6.0


def test_yellow_duration_parameter_roles():
    assert yellow_duration(36, 1.0, 2.0) == 3.5
    assert yellow_duration(36, 2.0, 1.0) == 6.0


def test_yellow_duration_errors():
    with pytest.raises(ValueError):
        yellow_duration(0)
    with pytest.raises(ValueError):
        yellow_duration(50, decel=0)


def test_phase_limits():
    assert Phase("a", 5, 3).duration == 8
    assert Phase("a", 5, 6, 2).duration == 13
    with pytest.raises(ValueError):
        Phase("a", 4, 3)
    with pytest.raises(ValueError):
        Phase("a", 10, 2)
    with pytest.raises(ValueError):
        Phase("a", 10, 7)
    with pytest.raises(ValueError):
        Phase("a", 10, 4, -1)


def test_plan_validation():
    with pytest.raises(ValueError):
        SignalPlan([])
    with pytest.raises(ValueError):
        SignalPlan([Phase("ns", 10, 3), Phase("NS", 10, 3)])


def test_cycle_length():
    assert plan().cycle_length() == 66


def test_state_at_green_and_yellow_boundary():
    p = plan()
    assert p.state_at(0) == ("NS", "green", 30)
    assert p.state_at(29) == ("NS", "green", 1)
    assert p.state_at(30) == ("NS", "yellow", 4)


def test_state_at_all_red_and_next_phase():
    p = plan()
    assert p.state_at(34) == ("NS", "all_red", 2)
    assert p.state_at(35) == ("NS", "all_red", 1)
    assert p.state_at(36) == ("EW", "green", 25)
    assert p.state_at(65) == ("EW", "all_red", 1)


def test_state_at_wraps_cycle():
    assert plan().state_at(66) == ("NS", "green", 30)
    assert plan().state_at(132 + 31) == ("NS", "yellow", 3)


def test_state_at_with_offset():
    p = plan(offset=10)
    assert p.state_at(10) == ("NS", "green", 30)
    assert p.state_at(5) == ("EW", "yellow", 4)


def test_state_at_negative_time():
    with pytest.raises(ValueError):
        plan().state_at(-1)


def test_green_split():
    p = plan()
    assert p.green_split("NS") == 45.5
    assert p.green_split("ew") == 37.9
    with pytest.raises(KeyError):
        p.green_split("left")


def test_wait_for_green():
    p = plan()
    assert p.wait_for_green("EW", 0) == 36
    assert p.wait_for_green("EW", 36) == 0
    assert p.wait_for_green("EW", 60) == 0
    assert p.wait_for_green("EW", 61) == 41
    assert p.wait_for_green("ns", 29) == 0
    assert p.wait_for_green("NS", 30) == 36


def test_wait_for_green_with_offset():
    assert plan(offset=6).wait_for_green("NS", 0) == 6


def test_extend_green_limit_inclusive():
    p = plan()
    assert p.extend_green("NS", 54) == 120
    assert p.phases[0].green == 84
    q = plan()
    with pytest.raises(ValueError):
        q.extend_green("NS", 55)
    assert q.phases[0].green == 30


def test_extend_green_custom_limit_and_errors():
    p = plan()
    assert p.extend_green("EW", 4, max_cycle=70) == 70
    with pytest.raises(ValueError):
        p.extend_green("EW", 0)
    with pytest.raises(KeyError):
        p.extend_green("XX", 1)


def test_parse_plan_optional_all_red():
    p = parse_plan(" A : 10/3 ,B:12/4/2")
    assert [(ph.name, ph.green, ph.yellow, ph.all_red) for ph in p.phases] == [
        ("A", 10, 3, 0),
        ("B", 12, 4, 2),
    ]


def test_parse_plan_errors():
    for text in ("NS30/4", "NS:30", "NS:a/4", "NS:3/4", "NS:30/4/1/1"):
        with pytest.raises(ValueError):
            parse_plan(text)


def test_plans_do_not_share_phases():
    first = plan()
    second = plan()
    first.extend_green("NS", 5)
    assert second.cycle_length() == 66
