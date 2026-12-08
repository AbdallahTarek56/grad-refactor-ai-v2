from datetime import datetime, timedelta, timezone

import pytest

from subject import ContactInbox, Submission, safe_redirect

NOW = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
SECRET = b"contact-form-secret-key"


@pytest.fixture
def inbox():
    return ContactInbox(SECRET)


def form(inbox, session="sess-1", now=NOW, **fields):
    data = {"name": "Lina", "email": "lina@mail.example", "subject": "Order", "message": "Where is my order?"}
    data.update(fields)
    data.setdefault("token", inbox.form_token(session, now))
    return data


def test_secret_length():
    with pytest.raises(ValueError):
        ContactInbox(b"short")


def test_token_round_trip(inbox):
    token = inbox.form_token("sess-1", NOW)
    assert token.startswith(f"{int(NOW.timestamp())}.")
    assert inbox.check_token("sess-1", token, NOW + timedelta(minutes=30)) is True
    with pytest.raises(ValueError):
        inbox.form_token("", NOW)


def test_token_wrong_session_or_tampered(inbox):
    token = inbox.form_token("sess-1", NOW)
    issued, signature = token.split(".")
    assert inbox.check_token("sess-2", token, NOW) is False
    assert inbox.check_token("sess-1", f"{int(issued) + 60}.{signature}", NOW) is False
    assert inbox.check_token("sess-1", f"{issued}.{'0' * 64}", NOW) is False
    assert inbox.check_token("sess-1", "garbage", NOW) is False
    assert inbox.check_token("sess-1", f"{issued}.{'é' * 64}", NOW) is False
    assert ContactInbox(b"another-secret-key-123").check_token("sess-1", token, NOW) is False


def test_token_expires(inbox):
    token = inbox.form_token("sess-1", NOW)
    assert inbox.check_token("sess-1", token, NOW + timedelta(hours=2)) is True
    assert inbox.check_token("sess-1", token, NOW + timedelta(hours=2, seconds=1)) is False


def test_submit_and_get(inbox):
    sub_id, redirect = inbox.submit(form(inbox, email=" Lina@Mail.Example "), "sess-1", NOW)
    assert redirect == "/contact/thanks"
    assert inbox.get(sub_id) == Submission(1, "Lina", "lina@mail.example", "Order", "Where is my order?", NOW)
    with pytest.raises(KeyError):
        inbox.get(2)


def test_submit_needs_valid_token(inbox):
    with pytest.raises(PermissionError):
        inbox.submit(form(inbox, token=""), "sess-1", NOW)
    with pytest.raises(PermissionError):
        inbox.submit(form(inbox, session="sess-other"), "sess-1", NOW)
    assert inbox.by_email("lina@mail.example") == []


def test_field_limits(inbox):
    for bad in ({"name": ""}, {"name": "n" * 101}, {"message": "   "}, {"message": "m" * 5001},
                {"subject": "s" * 151}, {"email": "not-an-email"}, {"email": "a@b"}):
        with pytest.raises(ValueError):
            inbox.submit(form(inbox, **bad), "sess-1", NOW)
    sub_id, _ = inbox.submit(form(inbox, subject="", message="m" * 5000), "sess-1", NOW)
    assert inbox.get(sub_id).subject == ""


def test_quotes_are_stored_literally(inbox):
    sub_id, _ = inbox.submit(form(inbox, name="O'Brien", message="x' OR '1'='1"), "sess-1", NOW)
    sub = inbox.get(sub_id)
    assert sub.name == "O'Brien"
    assert sub.message == "x' OR '1'='1"


def test_injected_email_lookup_finds_nothing(inbox):
    inbox.submit(form(inbox), "sess-1", NOW)
    assert inbox.by_email("x' OR '1'='1") == []
    assert inbox.by_email("' OR 1=1 --") == []
    assert [s.id for s in inbox.by_email("LINA@mail.example")] == [1]


def test_rate_limit_per_email(inbox):
    for minutes in (0, 10, 20):
        inbox.submit(form(inbox), "sess-1", NOW + timedelta(minutes=minutes))
    with pytest.raises(ValueError):
        inbox.submit(form(inbox), "sess-1", NOW + timedelta(minutes=30))
    inbox.submit(form(inbox, email="other@mail.example"), "sess-1", NOW + timedelta(minutes=30))
    later = NOW + timedelta(hours=1, minutes=1)
    inbox.submit(form(inbox, now=later), "sess-1", later)
    assert len(inbox.by_email("lina@mail.example")) == 4


@pytest.mark.parametrize("target", ["/orders/17", "/contact/thanks?ref=a", "https://shop.example/account", "http://www.shop.example/"])
def test_allowed_redirects_are_kept(target):
    assert safe_redirect(target) == target


@pytest.mark.parametrize(
    "target",
    ["https://evil.example/x", "//evil.example", "/\\evil.example", "javascript:alert(1)", "https://shop.example.evil.example/",
     "ftp://shop.example/", "orders", "", "https://user@evil.example"],
)
def test_foreign_redirects_go_to_default(target):
    assert safe_redirect(target) == "/contact/thanks"


def test_submit_redirects_to_safe_next(inbox):
    _, redirect = inbox.submit(form(inbox, next="/orders/17"), "sess-1", NOW)
    assert redirect == "/orders/17"
    _, redirect = inbox.submit(form(inbox, next="https://evil.example/phish"), "sess-1", NOW)
    assert redirect == "/contact/thanks"


def test_notification_escapes_values(inbox):
    sub_id, _ = inbox.submit(
        form(inbox, name="<script>alert(1)</script>", subject='"><img src=x onerror=alert(1)>', message="line 1\n<b>line 2</b>"),
        "sess-1",
        NOW,
    )
    page = inbox.notification_html(sub_id)
    assert "<script>" not in page and "<img" not in page
    assert "<h2>&quot;&gt;&lt;img src=x onerror=alert(1)&gt;</h2>" in page
    assert "From &lt;script&gt;alert(1)&lt;/script&gt; &lt;" in page
    assert "<p>line 1<br>&lt;b&gt;line 2&lt;/b&gt;</p>" in page


def test_notification_without_subject(inbox):
    sub_id, _ = inbox.submit(form(inbox, subject=""), "sess-1", NOW)
    page = inbox.notification_html(sub_id)
    assert page.startswith("<h2>(no subject)</h2>")
    assert '<a href="mailto:lina@mail.example">lina@mail.example</a>' in page
