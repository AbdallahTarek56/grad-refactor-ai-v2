from datetime import datetime, timedelta

import pytest

from subject import FileShare

NOW = datetime(2026, 12, 1, 12, 0)


@pytest.fixture
def share(tmp_path):
    s = FileShare(tmp_path / "storage")
    s.upload("ana", "reports/q1.pdf", b"quarter one", NOW)
    return s


def test_upload_writes_inside_storage(share, tmp_path):
    assert (tmp_path / "storage" / "reports" / "q1.pdf").read_bytes() == b"quarter one"
    stored = share.files["reports/q1.pdf"]
    assert (stored.owner, stored.size, stored.uploaded_at) == ("ana", 11, NOW)


def test_owner_downloads(share):
    assert share.download("ana", "reports/q1.pdf") == b"quarter one"
    assert share.download("ana", "reports/./q1.pdf") == b"quarter one"


def test_other_user_cannot_download_or_delete(share, tmp_path):
    with pytest.raises(PermissionError):
        share.download("bob", "reports/q1.pdf")
    with pytest.raises(PermissionError):
        share.delete("bob", "reports/q1.pdf")
    assert (tmp_path / "storage" / "reports" / "q1.pdf").exists()
    assert share.list_files("ana") == ["reports/q1.pdf"]


def test_other_user_cannot_overwrite(share):
    with pytest.raises(PermissionError):
        share.upload("bob", "reports/q1.pdf", b"hijacked", NOW)
    assert share.download("ana", "reports/q1.pdf") == b"quarter one"


@pytest.mark.parametrize("name", ["../escape.txt", "sub/../../x.txt", "reports/../../../etc.txt"])
def test_names_outside_storage_are_refused(share, tmp_path, name):
    with pytest.raises(ValueError):
        share.upload("ana", name, b"x", NOW)
    assert not (tmp_path / "escape.txt").exists()


def test_absolute_path_is_refused(share, tmp_path):
    target = tmp_path / "outside.txt"
    with pytest.raises(ValueError):
        share.upload("ana", str(target), b"x", NOW)
    assert not target.exists()
    with pytest.raises(ValueError):
        share.download("ana", str(tmp_path / "storage" / ".." / "outside.txt"))


def test_suffix_allow_list(share):
    for name in ("run.exe", "page.html", "script.py", "noext"):
        with pytest.raises(ValueError):
            share.upload("ana", name, b"x", NOW)
    assert share.upload("ana", "Photo.JPG", b"img", NOW).name == "Photo.JPG"


def test_name_and_size_limits(share):
    with pytest.raises(ValueError):
        share.upload("ana", "", b"x", NOW)
    with pytest.raises(ValueError):
        share.upload("ana", "a" * 197 + ".txt", b"x", NOW)
    with pytest.raises(ValueError):
        share.upload("ana", "big.txt", b"x" * (5 * 1024 * 1024 + 1), NOW)
    assert share.upload("ana", "full.txt", b"x" * (5 * 1024 * 1024), NOW).size == 5 * 1024 * 1024


def test_replace_own_file_keeps_links(share):
    link = share.create_link("ana", "reports/q1.pdf", NOW)
    share.upload("ana", "reports/q1.pdf", b"revised", NOW + timedelta(hours=1))
    assert share.open_link(link.token, NOW) == b"revised"


def test_delete_removes_file_and_links(share, tmp_path):
    link = share.create_link("ana", "reports/q1.pdf", NOW)
    share.delete("ana", "reports/q1.pdf")
    assert not (tmp_path / "storage" / "reports" / "q1.pdf").exists()
    assert share.list_files("ana") == []
    with pytest.raises(KeyError):
        share.open_link(link.token, NOW)


def test_unknown_file(share):
    with pytest.raises(KeyError):
        share.download("ana", "reports/q2.pdf")


def test_link_tokens_are_random(share):
    tokens = set()
    for i in range(40):
        share.upload("ana", f"f{i}.txt", b"x", NOW)
        tokens.add(share.create_link("ana", f"f{i}.txt", NOW).token)
    assert len(tokens) == 40
    assert all(len(t) == 32 for t in tokens)
    assert all(set(t) <= set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_") for t in tokens)


def test_link_works_for_anyone_until_expiry(share):
    link = share.create_link("ana", "reports/q1.pdf", NOW)
    assert link.expires_at == datetime(2026, 12, 8, 12, 0)
    assert share.open_link(link.token, link.expires_at) == b"quarter one"
    with pytest.raises(ValueError):
        share.open_link(link.token, link.expires_at + timedelta(seconds=1))
    with pytest.raises(KeyError):
        share.open_link(link.token, NOW)


def test_only_owner_creates_or_revokes_links(share):
    with pytest.raises(PermissionError):
        share.create_link("bob", "reports/q1.pdf", NOW)
    link = share.create_link("ana", "reports/q1.pdf", NOW)
    with pytest.raises(PermissionError):
        share.revoke_link("bob", link.token)
    assert share.open_link(link.token, NOW) == b"quarter one"
    share.revoke_link("ana", link.token)
    with pytest.raises(KeyError):
        share.open_link(link.token, NOW)


def test_open_link_limit_counts_only_live_links(share):
    for _ in range(3):
        share.create_link("ana", "reports/q1.pdf", NOW)
    with pytest.raises(ValueError):
        share.create_link("ana", "reports/q1.pdf", NOW)
    later = NOW + timedelta(days=8)
    assert share.create_link("ana", "reports/q1.pdf", later).expires_at == later + timedelta(days=7)
    assert len(share.files["reports/q1.pdf"].links) == 1


def test_guessed_token_finds_nothing(share):
    share.create_link("ana", "reports/q1.pdf", NOW)
    with pytest.raises(KeyError):
        share.open_link("reports/q1.pdf", NOW)


def test_list_files_per_user(share):
    share.upload("bob", "b.txt", b"b", NOW)
    share.upload("ana", "a.csv", b"a", NOW)
    assert share.list_files("ana") == ["a.csv", "reports/q1.pdf"]
    assert share.list_files("bob") == ["b.txt"]
    assert share.list_files("cy") == []
