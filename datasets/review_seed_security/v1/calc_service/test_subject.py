import pytest

from subject import FormulaBook, calculate, parse_formula, parse_number


@pytest.fixture
def book():
    b = FormulaBook()
    b.save("alice", "vat", "price * rate / 100")
    return b


def test_arithmetic_and_precedence():
    assert calculate("1 + 2 * 3") == 7
    assert calculate("(1 + 2) * 3") == 9
    assert calculate("7 // 2 + 7 % 2") == 4
    assert calculate("-2 ** 2") == -4
    assert calculate("+5 - -5") == 10
    assert calculate("10 / 4") == 2.5


def test_variables_and_functions():
    assert calculate("price * (1 + rate)", {"price": 200, "rate": 0.5}) == 300.0
    assert calculate("max(a, b, 3) + min(a, b)", {"a": 1, "b": 2}) == 4
    assert calculate("sqrt(16) + abs(-2) + round(2.567, 1)") == pytest.approx(8.6)
    with pytest.raises(ValueError):
        calculate("price * 2")


def test_code_injection_is_rejected():
    for text in (
        "__import__('os').getcwd()",
        "().__class__",
        "().__class__.__bases__[0].__subclasses__()",
        "open('secret.txt')",
        "(lambda: 1)()",
        "[x for x in (1, 2)]",
        "'abc' * 3",
        "abs.__self__",
        "x if 1 else 2",
        "1 < 2",
        "True + 1",
        "a[0]",
    ):
        with pytest.raises(ValueError):
            calculate(text, {"a": 1, "x": 1})


def test_only_plain_calls_of_allowed_functions():
    with pytest.raises(ValueError):
        parse_formula("pow(2, 3)")
    with pytest.raises(ValueError):
        parse_formula("round(2.5, ndigits=1)")
    with pytest.raises(ValueError):
        parse_formula("max(*a)")
    assert isinstance(parse_formula("max(1, 2)").body.func.id, str)


def test_formula_size_limits():
    with pytest.raises(ValueError):
        parse_formula("")
    with pytest.raises(ValueError):
        parse_formula("1+" * 100 + "1")
    with pytest.raises(ValueError):
        parse_formula("+".join(["1"] * 40))
    assert calculate("+".join(["1"] * 20)) == 20


def test_syntax_error_becomes_value_error():
    for text in ("1 +", "(2", "1 2", "x = 1"):
        with pytest.raises(ValueError):
            parse_formula(text)


def test_exponent_and_result_limits():
    with pytest.raises(ValueError):
        calculate("9 ** 999999")
    with pytest.raises(ValueError):
        calculate("2 ** -101")
    with pytest.raises(ValueError):
        calculate("10 ** 16")
    with pytest.raises(ValueError):
        calculate("99999999 * 99999999")
    assert calculate("2 ** 10") == 1024


def test_math_errors_become_value_errors():
    for text in ("1 / 0", "5 % 0", "sqrt(-1)", "min()", "sqrt(1, 2)"):
        with pytest.raises(ValueError):
            calculate(text)


def test_parse_number():
    assert parse_number(" 12 ") == 12
    assert parse_number("-3.5") == -3.5
    assert parse_number("1e3") == 1000.0
    for text in ("__import__('os').getcwd()", "().__class__", "[1]", "'7'", "True", "1+2j", "", "abc"):
        with pytest.raises(ValueError):
            parse_number(text)


def test_save_and_list(book):
    assert book.save("alice", "area", "w * h") == 2
    assert book.list_for("alice") == [(1, "vat", "price * rate / 100"), (2, "area", "w * h")]
    assert book.list_for("bob") == []


def test_save_validation(book):
    for name in ("Bad", "1abc", "a-b", "", "n" * 33):
        with pytest.raises(ValueError):
            book.save("alice", name, "1 + 1")
    with pytest.raises(ValueError):
        book.save("alice", "evil", "__import__('os').system('ls')")
    assert len(book.list_for("alice")) == 1


def test_saved_formula_limit():
    b = FormulaBook()
    for i in range(25):
        b.save("alice", f"f{i}", str(i))
    with pytest.raises(ValueError):
        b.save("alice", "one_more", "1")
    assert b.save("bob", "f0", "1") == 26


def test_run_with_text_values(book):
    assert book.run(1, "alice", {"price": "250", "rate": "14"}) == 35.0
    with pytest.raises(ValueError):
        book.run(1, "alice", {"price": "__import__('os').getcwd()", "rate": "14"})
    with pytest.raises(ValueError):
        book.run(1, "alice", {"price": "250"})


def test_other_users_cannot_touch_formula(book):
    with pytest.raises(PermissionError):
        book.run(1, "bob", {"price": "1", "rate": "1"})
    with pytest.raises(PermissionError):
        book.update(1, "bob", "0")
    with pytest.raises(PermissionError):
        book.delete(1, "bob")
    assert book.list_for("alice") == [(1, "vat", "price * rate / 100")]


def test_update_and_delete(book):
    with pytest.raises(ValueError):
        book.update(1, "alice", "().__class__")
    book.update(1, "alice", "price * 0.2")
    assert book.run(1, "alice", {"price": "50"}) == 10.0
    book.delete(1, "alice")
    with pytest.raises(KeyError):
        book.run(1, "alice", {})


def test_owner_names_with_quotes(book):
    book.save("O'Brien", "tip", "bill * 0.1")
    assert book.list_for("O'Brien") == [(2, "tip", "bill * 0.1")]
    assert book.list_for("x' OR '1'='1") == []
    assert book.list_for("' OR 1=1 --") == []
    with pytest.raises(PermissionError):
        book.run(2, "x' OR '1'='1", {"bill": "10"})
    assert book.run(2, "O'Brien", {"bill": "10"}) == 1.0
