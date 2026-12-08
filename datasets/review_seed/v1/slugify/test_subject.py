import pytest

from subject import SlugRegistry, is_valid_slug, slugify, transliterate


def test_transliterate():
    assert transliterate("Café Ñandú") == "Cafe Nandu"
    assert transliterate("Straße") == "Strasse"
    assert transliterate("Æble ø") == "AEble o"
    assert transliterate("a&b@c") == "a and b at c"
    assert transliterate("日本x") == "x"


def test_slugify_basic():
    assert slugify("Hello, World!") == "hello-world"
    assert slugify("  Multiple   spaces -- and___underscores ") == "multiple-spaces-and-underscores"


def test_slugify_accents_and_digits():
    assert slugify("Crème Brûlée 2024") == "creme-brulee-2024"


def test_slugify_empty():
    assert slugify("") == ""
    assert slugify("!!! ---") == ""


def test_slugify_separator():
    assert slugify("Hello World", separator="_") == "hello_world"
    with pytest.raises(ValueError):
        slugify("x", separator="")
    with pytest.raises(ValueError):
        slugify("x", separator="a")


def test_slugify_stopwords():
    assert slugify("The Art of War", stopwords={"the", "OF"}) == "art-war"
    assert slugify("The Of", stopwords={"the", "of"}) == "the-of"


def test_slugify_max_length_word_boundary():
    assert slugify("alpha beta gamma", max_length=10) == "alpha-beta"
    assert slugify("alpha beta gamma", max_length=9) == "alpha"
    assert slugify("alpha beta gamma", max_length=16) == "alpha-beta-gamma"
    assert slugify("alpha beta gamma", max_length=15) == "alpha-beta"


def test_slugify_max_length_cuts_long_first_word():
    assert slugify("Supercalifragilistic day", max_length=5) == "super"


def test_slugify_bad_max_length():
    with pytest.raises(ValueError):
        slugify("x", max_length=0)
    assert slugify("xy", max_length=1) == "x"


@pytest.mark.parametrize("slug", ["a", "abc-123", "a-b-c"])
def test_valid_slugs(slug):
    assert is_valid_slug(slug) is True


@pytest.mark.parametrize("slug", ["", "-a", "a-", "a--b", "Abc", "a b", "é", "a_b"])
def test_invalid_slugs(slug):
    assert is_valid_slug(slug) is False


def test_valid_slug_custom_separator():
    assert is_valid_slug("a_b", separator="_") is True
    assert is_valid_slug("a-b", separator="_") is False


def test_registry_collisions():
    registry = SlugRegistry()
    assert registry.claim("My Post") == "my-post"
    assert registry.claim("my post!") == "my-post-2"
    assert registry.claim("MY POST") == "my-post-3"
    assert registry.is_taken("My-Post-2") is True


def test_registry_reserved():
    registry = SlugRegistry(reserved=["Admin"])
    assert registry.is_taken("admin") is True
    assert registry.claim("admin") == "admin-2"
    assert registry.release("admin") is False
    assert registry.is_taken("admin") is True


def test_registry_release_and_reuse():
    registry = SlugRegistry()
    registry.claim("a b")
    registry.claim("a b")
    assert registry.release("a-b") is True
    assert registry.release("a-b") is False
    assert registry.claim("a b") == "a-b"
    assert registry.claim("a b") == "a-b-3"


def test_registry_max_length_shortens_base():
    registry = SlugRegistry(max_length=8)
    assert registry.claim("abcdefgh") == "abcdefgh"
    assert registry.claim("abcdefgh") == "abcdef-2"
    assert registry.claim("abcd efgh") == "abcd"
    assert registry.claim("abcd efgh") == "abcd-2"


def test_registry_strips_separator_before_suffix():
    registry = SlugRegistry(max_length=7)
    assert registry.claim("abcd efgh") == "abcd"
    registry2 = SlugRegistry(reserved=["abcd-ef"], max_length=7)
    assert registry2.claim("abcd ef") == "abcd-2"


def test_registry_empty_text():
    with pytest.raises(ValueError):
        SlugRegistry().claim("???")


def test_registries_independent():
    first = SlugRegistry()
    second = SlugRegistry()
    first.claim("x")
    assert second.claim("x") == "x"
