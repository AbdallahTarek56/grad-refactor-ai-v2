import pytest

from subject import Config, ConfigError

SAMPLE = """
; top comment
[Default]
timeout = 30
retries: 3

[Server]
Host = example.org   ; inline comment
port = 8080
url = http://x.test:9000/path#frag
debug = Yes
tags = a, b ,, c
timeout = 5

  # indented comment
[client]
name=app
"""


def config():
    return Config.from_string(SAMPLE)


def test_sections_sorted_without_default():
    assert config().sections() == ["client", "server"]


def test_get_case_insensitive_and_inline_comment():
    cfg = config()
    assert cfg.get("SERVER", "HOST") == "example.org"
    assert cfg.get(" server ", "host") == "example.org"


def test_separator_is_first_of_equals_or_colon():
    cfg = config()
    assert cfg.get("server", "url") == "http://x.test:9000/path#frag"
    assert cfg.get("default", "retries") == "3"


def test_hash_without_space_is_not_comment():
    cfg = Config.from_string("[a]\nk = v#1 ;real")
    assert cfg.get("a", "k") == "v#1"


def test_default_fallback_order():
    cfg = config()
    assert cfg.get("server", "timeout") == "5"
    assert cfg.get("client", "timeout") == "30"
    assert cfg.get("client", "missing") is None
    assert cfg.get("client", "missing", "z") == "z"
    assert cfg.get("nosuch", "retries") == "3"


def test_get_int():
    cfg = config()
    assert cfg.get_int("server", "port") == 8080
    assert cfg.get_int("server", "absent") is None
    assert cfg.get_int("server", "absent", 9) == 9
    with pytest.raises(ValueError):
        cfg.get_int("server", "host")


@pytest.mark.parametrize("word,expected", [("1", True), ("TRUE", True), ("on", True), ("yes", True),
                                           ("0", False), ("False", False), ("off", False), ("NO", False)])
def test_get_bool_words(word, expected):
    cfg = Config.from_string(f"[s]\nflag = {word}")
    assert cfg.get_bool("s", "flag") is expected


def test_get_bool_missing_and_invalid():
    cfg = config()
    assert cfg.get_bool("server", "debug") is True
    assert cfg.get_bool("server", "absent") is False
    assert cfg.get_bool("server", "absent", True) is True
    with pytest.raises(ValueError):
        cfg.get_bool("server", "host")


def test_get_list():
    cfg = config()
    assert cfg.get_list("server", "tags") == ["a", "b", "c"]
    assert cfg.get_list("server", "absent") == []
    cfg2 = Config.from_string("[s]\nk = x| y |")
    assert cfg2.get_list("s", "k", "|") == ["x", "y"]


def test_section_dict_merges_default():
    cfg = config()
    assert cfg.section_dict("Client") == {"timeout": "30", "retries": "3", "name": "app"}
    with pytest.raises(KeyError):
        cfg.section_dict("nosuch")


def test_override_recorded():
    cfg = Config.from_string("[a]\nk=1\nK=2\n[b]\nk=3")
    assert cfg.get("a", "k") == "2"
    assert cfg.overridden == [("a", "k")]


def test_strict_duplicate_raises_with_line():
    with pytest.raises(ConfigError) as info:
        Config.from_string("[a]\nk=1\n\nk=2", strict=True)
    assert info.value.line_number == 4


def test_reopened_section_keeps_keys():
    cfg = Config.from_string("[a]\nx=1\n[b]\ny=2\n[A]\nz=3")
    assert cfg.section_dict("a") == {"x": "1", "z": "3"}
    assert cfg.overridden == []


def test_key_outside_section():
    with pytest.raises(ConfigError) as info:
        Config.from_string("\nk = v")
    assert info.value.line_number == 2


@pytest.mark.parametrize("text", ["[a]\njustword", "[a\nk=v", "[  ]\nk=v", "[a]\n= v"])
def test_syntax_errors(text):
    with pytest.raises(ConfigError):
        Config.from_string(text)


def test_empty_text():
    cfg = Config.from_string("")
    assert cfg.sections() == []
    assert cfg.get("a", "b") is None


def test_empty_value_allowed():
    cfg = Config.from_string("[a]\nk =\n")
    assert cfg.get("a", "k") == ""


def test_instances_do_not_share_state():
    Config.from_string("[a]\nk=1\nk=2")
    fresh = Config.from_string("[a]\nk=1")
    assert fresh.overridden == []
    assert Config().data == {}
