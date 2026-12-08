import string
from datetime import datetime, timedelta

import pytest

from subject import Document, DocumentVault

NOW = datetime(2026, 12, 1, 12, 0)
URLSAFE = set(string.ascii_letters + string.digits + "-_")


@pytest.fixture
def vault(tmp_path):
    v = DocumentVault(tmp_path)
    v.upload("ann", "contract.pdf", b"%PDF ann")
    return v


def test_upload_writes_file(vault, tmp_path):
    doc = vault.upload("ann", "taxes/2026/summary.txt", b"hello")
    assert doc == Document("ann", "taxes/2026/summary.txt", 5, set())
    assert (tmp_path / "ann" / "taxes" / "2026" / "summary.txt").read_bytes() == b"hello"


def test_upload_refuses_paths_outside_user_folder(vault, tmp_path):
    for name in ("../escape.txt", "sub/../../x.txt", "../bob/planted.txt", str(tmp_path / "abs.txt")):
        with pytest.raises(ValueError):
            vault.upload("ann", name, b"x")
    assert not (tmp_path / "escape.txt").exists()
    assert not (tmp_path / "bob").exists()


def test_upload_refuses_bad_user_names(vault):
    for user in ("", "..", "ann/../bob", "a" * 33):
        with pytest.raises(ValueError):
            vault.upload(user, "x.txt", b"x")


def test_upload_type_and_size_limits(vault):
    with pytest.raises(ValueError):
        vault.upload("ann", "run.exe", b"MZ")
    with pytest.raises(ValueError):
        vault.upload("ann", "page.html", b"<script>")
    with pytest.raises(ValueError):
        vault.upload("ann", "big.pdf", b"x" * 2_000_001)
    assert vault.upload("ann", "PHOTO.JPG", b"x" * 2_000_000).size == 2_000_000


def test_upload_document_limit(tmp_path):
    vault = DocumentVault(tmp_path)
    for i in range(100):
        vault.upload("ann", f"d{i}.txt", b"x")
    with pytest.raises(ValueError):
        vault.upload("ann", "d100.txt", b"x")
    vault.upload("ann", "d5.txt", b"replaced")
    assert vault.read("ann", "ann", "d5.txt") == b"replaced"


def test_owner_reads_and_others_cannot(vault):
    assert vault.read("ann", "ann", "contract.pdf") == b"%PDF ann"
    with pytest.raises(PermissionError):
        vault.read("bob", "ann", "contract.pdf")
    with pytest.raises(KeyError):
        vault.read("ann", "ann", "missing.pdf")


def test_share_and_unshare(vault):
    vault.share("ann", "ann", "contract.pdf", "bob")
    assert vault.read("bob", "ann", "contract.pdf") == b"%PDF ann"
    vault.upload("ann", "contract.pdf", b"%PDF v2")
    assert vault.read("bob", "ann", "contract.pdf") == b"%PDF v2"
    vault.unshare("ann", "ann", "contract.pdf", "bob")
    with pytest.raises(PermissionError):
        vault.read("bob", "ann", "contract.pdf")


def test_only_owner_can_share(vault):
    vault.share("ann", "ann", "contract.pdf", "bob")
    with pytest.raises(PermissionError):
        vault.share("bob", "ann", "contract.pdf", "eve")
    with pytest.raises(PermissionError):
        vault.unshare("bob", "ann", "contract.pdf", "bob")
    with pytest.raises(PermissionError):
        vault.read("eve", "ann", "contract.pdf")
    assert vault.documents[("ann", "contract.pdf")].shared_with == {"bob"}


def test_delete_by_owner_only(vault, tmp_path):
    vault.share("ann", "ann", "contract.pdf", "bob")
    with pytest.raises(PermissionError):
        vault.delete("bob", "ann", "contract.pdf")
    assert (tmp_path / "ann" / "contract.pdf").exists()
    vault.delete("ann", "ann", "contract.pdf")
    assert not (tmp_path / "ann" / "contract.pdf").exists()
    assert vault.list_documents("ann") == []


def test_list_documents(vault):
    vault.upload("ann", "b/notes.txt", b"n")
    vault.upload("bob", "own.txt", b"o")
    assert vault.list_documents("ann") == ["b/notes.txt", "contract.pdf"]
    assert vault.list_documents("bob") == ["own.txt"]


def test_create_link_format(vault):
    tokens = {vault.create_link("ann", "ann", "contract.pdf", NOW) for _ in range(50)}
    assert len(tokens) == 50
    for token in tokens:
        link_id, secret = token.split(".")
        assert len(link_id) == 12 and set(link_id) <= set("0123456789abcdef")
        assert len(secret) == 32 and set(secret) <= URLSAFE


def test_create_link_owner_only(vault):
    vault.share("ann", "ann", "contract.pdf", "bob")
    with pytest.raises(PermissionError):
        vault.create_link("bob", "ann", "contract.pdf", NOW)
    assert vault.links == {}


def test_redeem_link_once(vault):
    token = vault.create_link("ann", "ann", "contract.pdf", NOW)
    assert vault.redeem_link(token, NOW + timedelta(minutes=59)) == b"%PDF ann"
    with pytest.raises(PermissionError):
        vault.redeem_link(token, NOW)


def test_redeem_link_wrong_or_expired(vault):
    token = vault.create_link("ann", "ann", "contract.pdf", NOW)
    link_id, secret = token.split(".")
    for bad in (f"{link_id}.{'A' * 32}", f"{link_id}.", link_id, "nope.x", f"{link_id}.é"):
        with pytest.raises(PermissionError):
            vault.redeem_link(bad, NOW)
    with pytest.raises(PermissionError):
        vault.redeem_link(token, NOW + timedelta(hours=1))
