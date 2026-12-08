import pytest

from subject import (
    DuplicateEmailError,
    EmailRegistry,
    is_valid_local,
    mask_email,
    normalize_domain,
    normalize_email,
    split_address,
)


def test_split_address():
    assert split_address("  a.b@x.com ") == ("a.b", "x.com")


@pytest.mark.parametrize("bad", ["ab.com", "a@b@c.com", "@x.com", "a@", ""])
def test_split_address_rejects(bad):
    with pytest.raises(ValueError):
        split_address(bad)


def test_is_valid_local():
    assert is_valid_local("john.doe+tag") is True
    assert is_valid_local("a") is True
    assert is_valid_local("x" * 64) is True
    assert is_valid_local("x" * 65) is False
    assert is_valid_local("") is False
    assert is_valid_local(".john") is False
    assert is_valid_local("john.") is False
    assert is_valid_local("jo..hn") is False
    assert is_valid_local("jo hn") is False
    assert is_valid_local("jöhn") is False


def test_normalize_domain():
    assert normalize_domain("Example.COM.") == "example.com"
    assert normalize_domain("GoogleMail.com") == "gmail.com"
    assert normalize_domain("sub-1.example.org") == "sub-1.example.org"


@pytest.mark.parametrize("bad", ["localhost", "a..com", "-a.com", "a-.com", "a_b.com", "x." + "a" * 64])
def test_normalize_domain_rejects(bad):
    with pytest.raises(ValueError):
        normalize_domain(bad)


def test_normalize_domain_label_length_boundary():
    assert normalize_domain("a" * 63 + ".com") == "a" * 63 + ".com"


def test_gmail_rules():
    assert normalize_email("John.Doe+news@GoogleMail.com") == "johndoe@gmail.com"
    assert normalize_email("j.o.h.n@gmail.com") == "john@gmail.com"


def test_plus_tag_providers_keep_dots():
    assert normalize_email("Jane.Roe+x+y@Outlook.com") == "jane.roe@outlook.com"


def test_yahoo_dash_tag():
    assert normalize_email("bob-shopping-2@yahoo.com") == "bob@yahoo.com"
    assert normalize_email("bob+x@yahoo.com") == "bob+x@yahoo.com"


def test_other_domain_only_lowercased():
    assert normalize_email("First.Last+tag@Company.io") == "first.last+tag@company.io"


def test_provider_rules_off():
    assert normalize_email("John.Doe+news@gmail.com", provider_rules=False) == "john.doe+news@gmail.com"


def test_normalize_email_errors():
    with pytest.raises(ValueError):
        normalize_email("+tag@gmail.com")
    with pytest.raises(ValueError):
        normalize_email("a..b@x.com")
    with pytest.raises(ValueError):
        normalize_email("a@nodot")


def test_mask_email():
    assert mask_email("john.doe@x.com") == "j******e@x.com"
    assert mask_email("abc@x.com") == "a*c@x.com"
    assert mask_email("ab@x.com") == "a*@x.com"
    assert mask_email("a@x.com") == "a*@x.com"


def test_registry_detects_duplicates():
    registry = EmailRegistry()
    assert registry.register("John.Doe@gmail.com", "acct1") == "johndoe@gmail.com"
    with pytest.raises(DuplicateEmailError):
        registry.register("johndoe+promo@googlemail.com", "acct2")
    assert registry.register("JOHNDOE@gmail.com", "acct1") == "johndoe@gmail.com"


def test_duplicate_error_is_value_error():
    registry = EmailRegistry()
    registry.register("a@x.com", "one")
    with pytest.raises(ValueError):
        registry.register("A@X.com", "two")


def test_owner_of():
    registry = EmailRegistry()
    registry.register("a.b@gmail.com", "acct")
    assert registry.owner_of("ab+z@gmail.com") == "acct"
    assert registry.owner_of("other@gmail.com") is None
    assert registry.owner_of("not an email") is None


def test_count_by_domain():
    registry = EmailRegistry()
    for i, address in enumerate(["a@b.com", "c@b.com", "d@a.com", "e@z.com", "f@z.com", "g@m.com"]):
        registry.register(address, f"acct{i}")
    assert registry.count_by_domain() == [("b.com", 2), ("z.com", 2), ("a.com", 1), ("m.com", 1)]
    assert EmailRegistry().count_by_domain() == []


def test_registries_independent():
    first = EmailRegistry()
    first.register("a@x.com", "one")
    second = EmailRegistry()
    assert second.register("a@x.com", "two") == "a@x.com"
