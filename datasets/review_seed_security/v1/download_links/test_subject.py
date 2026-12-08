import hashlib
import hmac
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from subject import DownloadService, SignedLink, parse_link

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
KEY = b"k" * 32
TOMORROW = 1796212800


@pytest.fixture
def files(tmp_path):
    root = tmp_path / "downloads"
    (root / "reports").mkdir(parents=True)
    (root / "guide.pdf").write_bytes(b"%PDF guide")
    (root / "reports" / "q4 2026.csv").write_bytes(b"a,b\n1,2\n")
    (root / "notes.txt").write_bytes(b"private")
    (tmp_path / "secret.pdf").write_bytes(b"outside")
    return root


@pytest.fixture
def svc(files):
    return DownloadService(files, KEY)


def test_key_must_be_long_enough(files):
    with pytest.raises(ValueError):
        DownloadService(files, b"short")


def test_create_signs_path_expiry_and_id(svc):
    link = svc.create("ana", "guide.pdf", NOW)
    assert link.path == "guide.pdf"
    assert link.expires == TOMORROW
    expected = hmac.new(KEY, f"guide.pdf|{TOMORROW}|{link.link_id}".encode(), hashlib.sha256).hexdigest()
    assert link.signature == expected


def test_link_ids_are_random(svc):
    ids = {svc.create("ana", "guide.pdf", NOW).link_id for _ in range(40)}
    assert len(ids) == 40
    assert all(len(i) == 12 for i in ids)


def test_url_round_trip(svc):
    link = svc.create("ana", "reports/q4 2026.csv", NOW)
    url = link.url()
    assert url.startswith("/dl/reports/q4%202026.csv?exp=")
    assert parse_link(url) == link


def test_download_returns_bytes(svc):
    assert svc.download(svc.create("ana", "guide.pdf", NOW).url(), NOW) == b"%PDF guide"
    assert svc.download(svc.create("ana", "reports/q4 2026.csv", NOW).url(), NOW) == b"a,b\n1,2\n"


def test_tampered_links_are_refused(svc):
    link = svc.create("ana", "guide.pdf", NOW)
    for bad in (
        replace(link, signature="0" * 64),
        replace(link, expires=link.expires + 3600),
        replace(link, link_id="forged"),
        replace(link, path="reports/q4 2026.csv"),
    ):
        with pytest.raises(PermissionError):
            svc.verify(bad, NOW)


def test_signature_from_other_key_is_refused(svc, files):
    other = DownloadService(files, b"x" * 32).create("ana", "guide.pdf", NOW)
    with pytest.raises(PermissionError):
        svc.download(other.url(), NOW)


def test_link_expires(svc):
    link = svc.create("ana", "guide.pdf", NOW, ttl=timedelta(hours=1))
    assert svc.verify(link, NOW + timedelta(minutes=59)).name == "guide.pdf"
    with pytest.raises(PermissionError):
        svc.verify(link, NOW + timedelta(hours=1))


def test_ttl_limits(svc):
    with pytest.raises(ValueError):
        svc.create("ana", "guide.pdf", NOW, ttl=timedelta(0))
    with pytest.raises(ValueError):
        svc.create("ana", "guide.pdf", NOW, ttl=timedelta(days=8))
    svc.create("ana", "guide.pdf", NOW, ttl=timedelta(days=7))


@pytest.mark.parametrize("name", ["../secret.pdf", "reports/../../secret.pdf"])
def test_paths_outside_folder_are_refused(svc, name):
    with pytest.raises(ValueError):
        svc.create("ana", name, NOW)


def test_absolute_path_is_refused(svc, files):
    with pytest.raises(ValueError):
        svc.create("ana", str(files.parent / "secret.pdf"), NOW)


def test_signed_link_cannot_escape_folder(files):
    svc = DownloadService(files, KEY)
    sig = hmac.new(KEY, f"../secret.pdf|{TOMORROW}|x".encode(), hashlib.sha256).hexdigest()
    with pytest.raises(ValueError):
        svc.verify(SignedLink("../secret.pdf", TOMORROW, "x", sig), NOW)


def test_only_allowed_suffixes_and_existing_files(svc):
    with pytest.raises(ValueError):
        svc.create("ana", "notes.txt", NOW)
    with pytest.raises(FileNotFoundError):
        svc.create("ana", "missing.pdf", NOW)


def test_download_limit(svc):
    url = svc.create("ana", "guide.pdf", NOW).url()
    for _ in range(5):
        svc.download(url, NOW)
    with pytest.raises(PermissionError):
        svc.download(url, NOW)


def test_revoke_only_by_creator(svc):
    link = svc.create("ana", "guide.pdf", NOW)
    with pytest.raises(PermissionError):
        svc.revoke("ben", link.link_id)
    assert svc.verify(link, NOW).name == "guide.pdf"
    svc.revoke("ana", link.link_id)
    with pytest.raises(PermissionError):
        svc.verify(link, NOW)
    with pytest.raises(KeyError):
        svc.revoke("ana", "unknown")
    assert svc.links_by("ana") == []


@pytest.mark.parametrize("url", ["/files/guide.pdf?exp=1&id=a&sig=b", "/dl/guide.pdf?exp=1&id=a", "/dl/guide.pdf?exp=-1&id=a&sig=b", "/dl/guide.pdf?exp=1&exp=2&id=a&sig=b"])
def test_parse_link_rejects_malformed(url):
    with pytest.raises(ValueError):
        parse_link(url)
