import pytest

from subject import Glossary, abbreviate, find_acronyms, load_glossary


def make():
    glossary = Glossary()
    glossary.add("API", "Application Programming Interface")
    glossary.add("cpu", "Central Processing Unit")
    return glossary


def test_add_returns_true_then_false_for_duplicate():
    glossary = Glossary()
    assert glossary.add("api", "Application Programming Interface") is True
    assert glossary.add("API", "application programming interface") is False
    assert glossary.add("API", "Academic Performance Index") is True
    assert glossary.lookup("Api") == ["Application Programming Interface", "Academic Performance Index"]
    assert len(glossary) == 1


@pytest.mark.parametrize("acronym", ["A", "ABCDEFGHIJK", "A-B", "12", "  "])
def test_add_rejects_bad_acronym(acronym):
    with pytest.raises(ValueError):
        Glossary().add(acronym, "x")


def test_add_length_boundaries_ok():
    glossary = Glossary()
    assert glossary.add("AB", "two") is True
    assert glossary.add("ABCDEFGHIJ", "ten") is True
    assert glossary.add("B2B", "business to business") is True


def test_add_rejects_empty_expansion():
    with pytest.raises(ValueError):
        Glossary().add("OK", "   ")


def test_lookup_unknown_and_copy():
    glossary = make()
    assert glossary.lookup("XYZ") == []
    result = glossary.lookup("api")
    result.append("junk")
    assert glossary.lookup("API") == ["Application Programming Interface"]


def test_expand_first_only():
    text = "The API calls the API. CPU load is high."
    assert make().expand_text(text) == (
        "The Application Programming Interface (API) calls the API. "
        "Central Processing Unit (CPU) load is high."
    )


def test_expand_all():
    assert make().expand_text("API and API", first_only=False) == (
        "Application Programming Interface (API) and Application Programming Interface (API)"
    )


def test_expand_plural():
    assert make().expand_text("Two APIs, one API") == (
        "Two Application Programming Interfaces (APIs), one API"
    )


def test_expand_ignores_lowercase_and_partial_words():
    assert make().expand_text("api Api RAPID APIX") == "api Api RAPID APIX"


def test_expand_unknown_left_alone():
    assert make().expand_text("NASA rocks") == "NASA rocks"
    assert make().expand_text("") == ""


def test_expand_calls_independent():
    glossary = make()
    first = glossary.expand_text("API")
    second = glossary.expand_text("API")
    assert first == second == "Application Programming Interface (API)"


def test_find_acronyms_order_and_dedupe():
    assert find_acronyms("Use HTTP and JSON over HTTP; APIs too, A or I") == ["HTTP", "JSON", "API"]


def test_find_acronyms_min_length_and_digit_start():
    assert find_acronyms("A B2B 3D UK", min_length=3) == ["B2B"]
    assert find_acronyms("A B2B 3D UK") == ["B2B", "UK"]


def test_unknown_in():
    assert make().unknown_in("API on CPU with GPU and RAM") == ["GPU", "RAM"]
    assert make().unknown_in("nothing here") == []


def test_abbreviate():
    assert abbreviate("Department of Motor Vehicles") == "DMV"
    assert abbreviate("portable network graphics") == "PNG"
    assert abbreviate("The point-of-sale terminal") == "TPST"
    assert abbreviate("  ") == ""
    assert abbreviate("Of Mice and Men") == "OMM"


def test_load_glossary():
    lines = ["# comment", "", "API = Application Programming Interface", "url: Uniform Resource Locator"]
    glossary = load_glossary(lines)
    assert glossary.lookup("URL") == ["Uniform Resource Locator"]
    assert len(glossary) == 2


def test_load_glossary_into_existing():
    glossary = make()
    returned = load_glossary(["RAM = Random Access Memory"], glossary)
    assert returned is glossary
    assert len(glossary) == 3


def test_load_glossary_errors_with_line_number():
    with pytest.raises(ValueError, match="line 2"):
        load_glossary(["API = x", "no separator here"])
    with pytest.raises(ValueError, match="line 3"):
        load_glossary(["", "# c", "X = y"])


def test_glossaries_do_not_share_state():
    load_glossary(["ABC = alpha"])
    assert len(load_glossary([])) == 0
