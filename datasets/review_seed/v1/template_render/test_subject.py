import pytest

from subject import (
    MissingVariableError,
    Template,
    TemplateSyntaxError,
    escape_html,
    render,
    resolve,
)


class User:
    def __init__(self, name):
        self.name = name


def test_escape_html():
    assert escape_html("<a href=\"x\">Tom & 'Jerry'</a>") == (
        "&lt;a href=&quot;x&quot;&gt;Tom &amp; &#39;Jerry&#39;&lt;/a&gt;"
    )
    assert escape_html("&amp;") == "&amp;amp;"
    assert escape_html("") == ""


def test_resolve_dicts_and_attributes():
    context = {"user": User("Ann"), "meta": {"tags": {"first": "x"}}}
    assert resolve(context, "user.name") == "Ann"
    assert resolve(context, "meta.tags.first") == "x"


def test_resolve_missing_names_full_path():
    with pytest.raises(MissingVariableError) as info:
        resolve({"user": User("Ann")}, "user.email")
    assert info.value.args[0] == "user.email"
    with pytest.raises(MissingVariableError):
        resolve({}, "a")


def test_simple_render():
    assert render("Hello, {{name}}!", {"name": "World"}) == "Hello, World!"
    assert render("{{ a }}{{b}}", {"a": 1, "b": 2}) == "12"


def test_render_escapes_by_default():
    assert render("<p>{{ x }}</p>", {"x": "<b>&"}) == "<p>&lt;b&gt;&amp;</p>"


def test_raw_filter_skips_escaping():
    assert render("{{ x|raw }}", {"x": "<b>"}) == "<b>"


def test_filters_left_to_right():
    assert render("{{ x|strip|upper }}", {"x": "  hi  "}) == "HI"
    assert render("{{ x | title }}", {"x": "hello world"}) == "Hello World"
    assert render("{{ x|lower|raw }}", {"x": "A<B"}) == "a<b"


def test_escape_after_filters():
    assert render("{{ x|upper }}", {"x": "a&b"}) == "A&amp;B"


def test_none_and_numbers():
    assert render("[{{ n }}]", {"n": None}) == "[]"
    assert render("{{ n }}", {"n": 3.5}) == "3.5"
    assert render("{{ n }}", {"n": 0}) == "0"


def test_escaped_braces():
    assert render("\\{{ name }} is {{ name }}", {"name": "x"}) == "{{ name }} is x"


def test_lone_braces_are_text():
    assert render("a { b } }} c", {}) == "a { b } }} c"


def test_missing_non_strict_records():
    template = Template("{{a}}-{{b}}-{{a}}")
    assert template.render({"b": "B"}) == "-B-"
    assert template.missing == ["a", "a"]
    template.render({"a": 1, "b": 2})
    assert template.missing == []


def test_missing_strict_raises():
    with pytest.raises(MissingVariableError):
        render("{{ gone }}", {}, strict=True)
    with pytest.raises(KeyError):
        render("{{ gone }}", None, strict=True)


def test_syntax_errors_with_position():
    with pytest.raises(TemplateSyntaxError) as info:
        Template("ab {{ name")
    assert info.value.position == 3
    with pytest.raises(TemplateSyntaxError):
        Template("{{ }}")
    with pytest.raises(TemplateSyntaxError) as info:
        Template("x{{ a|shout }}")
    assert info.value.position == 1


def test_placeholders_order_and_dedupe():
    template = Template("{{ b }} {{a.c|upper}} {{ b }} \\{{ z }}")
    assert template.placeholders() == ["b", "a.c"]
    assert Template("no vars").placeholders() == []


def test_render_empty_and_no_context():
    assert render("", {}) == ""
    assert render("static") == "static"


def test_template_reusable():
    template = Template("Hi {{ who }}")
    assert template.render({"who": "A"}) == "Hi A"
    assert template.render({"who": "B"}) == "Hi B"


def test_compiled_parts():
    assert Template("a{{ x|upper }}b").parts == [("text", "a", []), ("var", "x", ["upper"]), ("text", "b", [])]
