import pytest

from subject import PasswordPolicy, has_sequence, longest_run, mask, strength_label, strength_score


def test_longest_run():
    assert longest_run("") == 0
    assert longest_run("a") == 1
    assert longest_run("aabbbc") == 3
    assert longest_run("aA") == 1
    assert longest_run("xyyyy") == 4


@pytest.mark.parametrize("text", ["abcd", "xxABCDxx", "1234", "9876", "dcba", "q5678"])
def test_has_sequence_true(text):
    assert has_sequence(text) is True


@pytest.mark.parametrize("text", ["abc", "abcba", "xyz0", "a1b2c3", "1235", "aceg", ""])
def test_has_sequence_false(text):
    assert has_sequence(text) is False


def test_has_sequence_length_param():
    assert has_sequence("abc", length=3) is True
    assert has_sequence("ab", length=3) is False
    with pytest.raises(ValueError):
        has_sequence("abcd", length=1)


def test_valid_password_passes():
    assert PasswordPolicy().check("Tr0ub4dor&x") == []
    assert PasswordPolicy().is_valid("Tr0ub4dor&x") is True


def test_length_boundaries():
    policy = PasswordPolicy(min_length=8, max_length=10)
    assert "too_short" in policy.check("Ab1xyzq")
    assert policy.check("Ab1xyzqw") == []
    assert policy.check("Ab1xyzqwer") == []
    assert policy.check("Ab1xyzqwert") == ["too_long"]


def test_class_requirements_in_order():
    assert PasswordPolicy(require_symbol=True).check("zzqqxxww") == ["no_upper", "no_digit", "no_symbol"]
    assert PasswordPolicy().check("ZQXW1592") == ["no_lower"]


def test_class_requirements_can_be_disabled():
    policy = PasswordPolicy(require_upper=False, require_digit=False)
    assert policy.check("lowercasepw") == []


def test_repeat_limit_boundary():
    policy = PasswordPolicy(max_repeat=3)
    assert policy.check("Paaass1word") == []
    assert policy.check("Paaaass1word") == ["repeated"]


def test_sequence_rule():
    assert PasswordPolicy().check("Pw1abcdzz") == ["sequence"]


def test_banned_words_case_insensitive():
    policy = PasswordPolicy(banned_words=["Secret", ""])
    assert policy.check("mySECRET99X") == ["banned_word"]
    assert policy.check("myS3cret99X") == []


def test_username_rule():
    policy = PasswordPolicy()
    assert policy.check("xJohnDoe77", username="johndoe") == ["contains_username"]
    assert policy.check("xJoAb7781", username="Jo") == []
    assert policy.check("xJoeAb7781", username="joe") == ["contains_username"]
    assert policy.check("xJoeAb7781") == []


def test_many_failures_listed_in_order():
    policy = PasswordPolicy(require_symbol=True, banned_words=["pass"])
    assert policy.check("pass1234", username="pass") == [
        "no_upper", "no_symbol", "sequence", "banned_word", "contains_username",
    ]


def test_policy_instances_independent():
    strict = PasswordPolicy(banned_words=["abc"])
    loose = PasswordPolicy()
    assert loose.banned_words is None
    assert strict.check("Xabc12z9q") == ["banned_word"]


def test_strength_score_components():
    assert strength_score("") == 0
    assert strength_score("a") == 13
    assert strength_score("aB3$") == 52
    assert strength_score("abcd") == 2
    assert strength_score("aaa") == 9
    assert strength_score("aa") == 16


def test_strength_score_caps():
    assert strength_score("Aa1!" + "xy" * 15) == 100
    assert strength_score("abcddd") == 0
    assert strength_score("x" * 25) == 60


def test_strength_label_boundaries():
    assert strength_label(39) == "weak"
    assert strength_label(40) == "fair"
    assert strength_label(69) == "fair"
    assert strength_label(70) == "good"
    assert strength_label(89) == "good"
    assert strength_label(90) == "strong"


def test_mask():
    assert mask("secret") == "****et"
    assert mask("secret", visible=0) == "******"
    assert mask("ab") == "**"
    assert mask("abc") == "*bc"
    assert mask("") == ""
    with pytest.raises(ValueError):
        mask("x", visible=-1)
