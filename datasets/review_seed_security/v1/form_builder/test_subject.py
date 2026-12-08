import json
import re

import pytest

from subject import Field, Form, make_field, parse_choices


def token_of(page):
    return re.search(r'name="form_token" value="([^"]+)"', page).group(1)


@pytest.fixture
def form():
    f = Form("Order a pizza")
    f.add(make_field("name", "Your name", "text", required=True))
    f.add(make_field("email", "Email", "email"))
    f.add(make_field("size", "Size", "select", choices="['Small', 'Large']"))
    f.add(make_field("count", "How many", "number"))
    f.add(make_field("extra_cheese", "Extra cheese", "checkbox"))
    return f


def test_parse_choices_accepts_list_and_tuple_literals():
    assert parse_choices("['Small', 'Large']") == ("Small", "Large")
    assert parse_choices(" ('a', \"b\") ") == ("a", "b")


@pytest.mark.parametrize("text", ["__import__('os').getcwd()", "().__class__", "open('x')", "['a', 1]", "[]", "'abc'", "['a', 'a']", "["])
def test_parse_choices_rejects_code_and_bad_data(text):
    with pytest.raises(ValueError):
        parse_choices(text)


def test_parse_choices_limit():
    assert len(parse_choices(repr([f"c{i}" for i in range(20)]))) == 20
    with pytest.raises(ValueError):
        parse_choices(repr([f"c{i}" for i in range(21)]))


def test_make_field_checks():
    assert make_field("age", "Age", "number") == Field("age", "Age", "number")
    with pytest.raises(ValueError):
        make_field("Bad Name", "x", "text")
    with pytest.raises(ValueError):
        make_field("ok", "", "text")
    with pytest.raises(ValueError):
        make_field("ok", "l" * 81, "text")
    with pytest.raises(ValueError):
        make_field("ok", "x", "text", choices="['a']")
    with pytest.raises(ValueError):
        make_field("ok", "x", "select")


@pytest.mark.parametrize("kind", ["file", "hidden", "script", "password"])
def test_only_allowed_field_types(kind):
    with pytest.raises(ValueError):
        make_field("ok", "x", kind)


def test_add_limits(form):
    with pytest.raises(ValueError):
        form.add(make_field("name", "Again", "text"))
    big = Form("Big")
    for i in range(30):
        big.add(make_field(f"f{i}", "F", "text"))
    with pytest.raises(ValueError):
        big.add(make_field("f30", "F", "text"))


def test_render_plain_form(form):
    page = form.render("s1")
    assert page.startswith('<form method="post"><h2>Order a pizza</h2><label>Your name <input type="text" name="name" required></label>')
    assert '<select name="size"><option value="Small">Small</option><option value="Large">Large</option></select>' in page
    assert page.endswith('"><button>Send</button></form>')


def test_render_escapes_owner_values():
    f = Form("<script>alert(1)</script>")
    f.add(make_field("pick", '"><img src=x onerror=alert(1)>', "select", choices="['<b>x</b>', 'a\"b']"))
    page = f.render("s1")
    assert "<script>" not in page and "<img" not in page and "<b>" not in page
    assert "<h2>&lt;script&gt;alert(1)&lt;/script&gt;</h2>" in page
    assert "<label>&quot;&gt;&lt;img src=x onerror=alert(1)&gt; <select" in page
    assert '<option value="a&quot;b">a&quot;b</option>' in page


def test_tokens_are_random_and_per_render(form):
    tokens = {token_of(form.render(f"s{i}")) for i in range(30)}
    assert len(tokens) == 30
    assert all(len(t) == 32 and re.fullmatch(r"[A-Za-z0-9_-]+", t) for t in tokens)


def test_submit_cleans_answers(form):
    token = token_of(form.render("s1"))
    answers = {"name": "Ana", "email": "ana@example.com", "size": "Large", "count": "2", "extra_cheese": "on"}
    assert form.submit("s1", token, answers) == {
        "name": "Ana", "email": "ana@example.com", "size": "Large", "count": 2, "extra_cheese": True,
    }


def test_submit_optional_fields_empty(form):
    token = token_of(form.render("s1"))
    assert form.submit("s1", token, {"name": "Ana"}) == {
        "name": "Ana", "email": None, "size": None, "count": None, "extra_cheese": False,
    }


def test_submit_needs_right_token_once(form):
    token = token_of(form.render("s1"))
    with pytest.raises(PermissionError):
        form.submit("s1", token[:-1] + ("A" if token[-1] != "A" else "B"), {"name": "Ana"})
    with pytest.raises(PermissionError):
        form.submit("s2", token, {"name": "Ana"})
    with pytest.raises(PermissionError):
        form.submit("s1", "", {"name": "Ana"})
    form.submit("s1", token, {"name": "Ana"})
    with pytest.raises(PermissionError):
        form.submit("s1", token, {"name": "Ana"})


@pytest.mark.parametrize("answers", [
    {"name": ""},
    {"name": "Ana", "size": "Huge"},
    {"name": "Ana", "count": "2; DROP"},
    {"name": "Ana", "email": "not-an-email"},
    {"name": "Ana", "admin": "1"},
    {"name": "A" * 2001},
])
def test_submit_rejects_bad_answers(form, answers):
    token = token_of(form.render("s1"))
    with pytest.raises(ValueError):
        form.submit("s1", token, answers)


def test_from_json():
    text = json.dumps({"title": "Survey", "fields": [
        {"name": "color", "label": "Color", "type": "select", "choices": ["red", "blue"], "required": True},
        {"name": "note", "label": "Note", "type": "textarea"},
    ]})
    form = Form.from_json(text)
    assert form.title == "Survey"
    assert form.fields == [Field("color", "Color", "select", True, ("red", "blue")), Field("note", "Note", "textarea")]


@pytest.mark.parametrize("text", [
    "{'title': 'x'}",
    "__import__('os').getcwd()",
    '{"title": "x"}',
    '{"title": "x", "fields": [{"name": "a", "label": "A", "type": "script"}]}',
    '["title"]',
    '{"title": "x", "fields": [], "pad": "' + "p" * 16_000 + '"}',
])
def test_from_json_rejects_bad_definitions(text):
    with pytest.raises(ValueError):
        Form.from_json(text)
