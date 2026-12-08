import pytest

from subject import (
    RGB,
    audit_pairs,
    best_text_color,
    contrast_ratio,
    mix,
    parse_hex,
    relative_luminance,
    wcag_level,
)

BLACK = RGB(0, 0, 0)
WHITE = RGB(255, 255, 255)


def test_rgb_validation():
    assert RGB(0, 255, 0).g == 255
    with pytest.raises(ValueError):
        RGB(256, 0, 0)
    with pytest.raises(ValueError):
        RGB(0, -1, 0)
    with pytest.raises(TypeError):
        RGB(0, 0, 1.5)
    with pytest.raises(TypeError):
        RGB(True, 0, 0)


def test_to_hex():
    assert RGB(26, 43, 60).to_hex() == "#1a2b3c"
    assert RGB(26, 43, 60).to_hex(upper=True) == "#1A2B3C"
    assert RGB(0, 0, 5).to_hex() == "#000005"


def test_parse_hex_forms():
    assert parse_hex("#1a2B3c") == RGB(26, 43, 60)
    assert parse_hex(" 1A2B3C ") == RGB(26, 43, 60)
    assert parse_hex("#abc") == RGB(170, 187, 204)
    assert parse_hex("fff") == WHITE


def test_parse_hex_channel_order():
    assert parse_hex("#ff0000") == RGB(255, 0, 0)
    assert parse_hex("#00ff00") == RGB(0, 255, 0)
    assert parse_hex("#0000ff") == RGB(0, 0, 255)


@pytest.mark.parametrize("bad", ["", "#", "#12", "#1234", "#12345g", "#1234567", "red"])
def test_parse_hex_rejects(bad):
    with pytest.raises(ValueError):
        parse_hex(bad)


def test_relative_luminance_extremes():
    assert relative_luminance(BLACK) == 0.0
    assert relative_luminance(WHITE) == 1.0


def test_relative_luminance_channel_weights():
    assert round(relative_luminance(RGB(255, 0, 0)), 4) == 0.2126
    assert round(relative_luminance(RGB(0, 255, 0)), 4) == 0.7152
    assert round(relative_luminance(RGB(0, 0, 255)), 4) == 0.0722


def test_relative_luminance_linear_segment():
    assert round(relative_luminance(RGB(10, 10, 10)), 6) == round(10 / 255 / 12.92, 6)
    assert round(relative_luminance(RGB(11, 11, 11)), 6) == 0.003347


def test_contrast_ratio_known_values():
    assert contrast_ratio(BLACK, WHITE) == 21.0
    assert contrast_ratio(WHITE, BLACK) == 21.0
    assert contrast_ratio(WHITE, WHITE) == 1.0
    assert contrast_ratio(parse_hex("#767676"), WHITE) == 4.54
    assert contrast_ratio(parse_hex("#777777"), WHITE) == 4.48


def test_wcag_level_normal_boundaries():
    assert wcag_level(7.0) == "AAA"
    assert wcag_level(6.99) == "AA"
    assert wcag_level(4.5) == "AA"
    assert wcag_level(4.49) == "fail"


def test_wcag_level_large_boundaries():
    assert wcag_level(4.5, large_text=True) == "AAA"
    assert wcag_level(4.49, large_text=True) == "AA"
    assert wcag_level(3.0, large_text=True) == "AA"
    assert wcag_level(2.99, large_text=True) == "fail"


def test_mix_default_and_weight():
    assert mix(BLACK, WHITE) == RGB(128, 128, 128)
    assert mix(RGB(200, 0, 0), RGB(0, 0, 100), 0.75) == RGB(150, 0, 25)
    assert mix(RGB(200, 0, 0), RGB(0, 0, 100), 0.25) == RGB(50, 0, 75)


def test_mix_weight_bounds():
    assert mix(RGB(1, 2, 3), RGB(9, 9, 9), 1.0) == RGB(1, 2, 3)
    assert mix(RGB(1, 2, 3), RGB(9, 9, 9), 0.0) == RGB(9, 9, 9)
    with pytest.raises(ValueError):
        mix(BLACK, WHITE, 1.01)
    with pytest.raises(ValueError):
        mix(BLACK, WHITE, -0.01)


def test_best_text_color_defaults():
    assert best_text_color(parse_hex("#ffff00")) == BLACK
    assert best_text_color(parse_hex("#000080")) == WHITE


def test_best_text_color_tie_keeps_first_and_empty():
    first, second = RGB(10, 10, 10), RGB(10, 10, 10)
    assert best_text_color(WHITE, [first, second]) is first
    with pytest.raises(ValueError):
        best_text_color(WHITE, [])


def test_best_text_color_custom_candidates():
    gray = parse_hex("#777777")
    navy = parse_hex("#000080")
    assert best_text_color(WHITE, [gray, navy]) == navy


def test_audit_pairs_sorted_worst_first():
    rows = audit_pairs([("#000000", "#ffffff"), ("#777777", "#ffffff"), ("#767676", "#fff")])
    assert rows == [
        ("#777777", "#ffffff", 4.48, "fail"),
        ("#767676", "#fff", 4.54, "AA"),
        ("#000000", "#ffffff", 21.0, "AAA"),
    ]


def test_audit_pairs_large_text_and_empty():
    assert audit_pairs([("#777777", "#ffffff")], large_text=True) == [("#777777", "#ffffff", 4.48, "AA")]
    assert audit_pairs([]) == []
