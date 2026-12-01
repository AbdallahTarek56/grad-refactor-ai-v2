from datetime import datetime

import pytest

from subject import AlbumService, PhotoFolder

NOW = datetime(2026, 12, 1, 10, 30)
JPEG = b"\xff\xd8\xff\xe0fake-jpeg"


@pytest.fixture
def svc(tmp_path):
    s = AlbumService(tmp_path / "storage")
    s.create_album("alice", "Summer 2026")
    s.upload(1, "alice", "beach.jpg", JPEG, "At the beach", NOW)
    return s


def test_create_album_ids_and_title_rules(tmp_path):
    s = AlbumService(tmp_path)
    assert s.create_album("alice", "  Trip  ") == 1
    assert s.albums[1].title == "Trip"
    assert s.create_album("bob", "x" * 80) == 2
    with pytest.raises(ValueError):
        s.create_album("bob", "   ")
    with pytest.raises(ValueError):
        s.create_album("bob", "x" * 81)
    with pytest.raises(ValueError):
        s.create_album("", "Trip")


def test_upload_writes_file_inside_album_folder(svc, tmp_path):
    assert (tmp_path / "storage" / "album-1" / "beach.jpg").read_bytes() == JPEG
    photo = svc.upload(1, "alice", "2026/july/pool.PNG", b"png", "", NOW)
    assert photo.size == 3 and photo.uploaded_at == NOW
    assert (tmp_path / "storage" / "album-1" / "2026" / "july" / "pool.PNG").exists()


def test_upload_rejects_paths_outside_the_folder(svc, tmp_path):
    outside = str(tmp_path / "abs.jpg")
    for name in ("../escape.jpg", "sub/../../x.jpg", "../album-2/x.jpg", outside):
        with pytest.raises(ValueError):
            svc.upload(1, "alice", name, JPEG, "", NOW)
    assert not (tmp_path / "storage" / "escape.jpg").exists()
    assert not (tmp_path / "abs.jpg").exists()
    assert list(svc.albums[1].photos) == ["beach.jpg"]


def test_photo_folder_containment(tmp_path):
    folder = PhotoFolder(tmp_path / "f")
    folder.write("a/b.jpg", b"1")
    assert folder.read("a/b.jpg") == b"1"
    with pytest.raises(ValueError):
        folder.read("../../etc/passwd")
    with pytest.raises(ValueError):
        folder.write("a/../../x.jpg", b"2")
    with pytest.raises(ValueError):
        folder.delete("../f2/x.jpg")


def test_upload_extension_allow_list(svc):
    for name in ("shell.php", "notes.txt", "photo.jpg.exe", "noext"):
        with pytest.raises(ValueError):
            svc.upload(1, "alice", name, JPEG, "", NOW)
    assert svc.upload(1, "alice", "a.WEBP", JPEG, "", NOW).name == "a.WEBP"


def test_upload_size_and_caption_limits(svc):
    with pytest.raises(ValueError):
        svc.upload(1, "alice", "big.jpg", b"x" * 2_000_001, "", NOW)
    with pytest.raises(ValueError):
        svc.upload(1, "alice", "empty.jpg", b"", "", NOW)
    with pytest.raises(ValueError):
        svc.upload(1, "alice", "c.jpg", JPEG, "c" * 201, NOW)
    assert svc.upload(1, "alice", "max.jpg", b"x" * 2_000_000, "c" * 200, NOW).size == 2_000_000


def test_album_photo_limit(tmp_path):
    s = AlbumService(tmp_path)
    s.create_album("alice", "Many")
    for i in range(50):
        s.upload(1, "alice", f"p{i}.jpg", JPEG, "", NOW)
    with pytest.raises(ValueError):
        s.upload(1, "alice", "p50.jpg", JPEG, "", NOW)
    s.upload(1, "alice", "p0.jpg", b"new", "replaced", NOW)
    assert s.albums[1].photos["p0.jpg"].caption == "replaced"


def test_only_owner_can_upload_or_remove(svc, tmp_path):
    svc.share(1, "alice", "bob")
    with pytest.raises(PermissionError):
        svc.upload(1, "bob", "mine.jpg", JPEG, "", NOW)
    with pytest.raises(PermissionError):
        svc.remove(1, "bob", "beach.jpg")
    assert "beach.jpg" in svc.albums[1].photos
    assert (tmp_path / "storage" / "album-1" / "beach.jpg").exists()


def test_owner_removes_photo(svc, tmp_path):
    svc.remove(1, "alice", "beach.jpg")
    assert svc.albums[1].photos == {}
    assert not (tmp_path / "storage" / "album-1" / "beach.jpg").exists()
    with pytest.raises(KeyError):
        svc.remove(1, "alice", "beach.jpg")


def test_download_needs_view_access(svc):
    with pytest.raises(PermissionError):
        svc.download(1, "mallory", "beach.jpg")
    svc.share(1, "alice", "bob")
    assert svc.download(1, "bob", "beach.jpg") == JPEG
    assert svc.download(1, "alice", "beach.jpg") == JPEG
    with pytest.raises(KeyError):
        svc.download(1, "bob", "../album-1/beach.jpg")


def test_share_and_unshare(svc):
    svc.share(1, "alice", "bob")
    assert svc.albums[1].can_view("bob")
    with pytest.raises(ValueError):
        svc.share(1, "alice", "alice")
    with pytest.raises(PermissionError):
        svc.share(1, "bob", "mallory")
    with pytest.raises(PermissionError):
        svc.unshare(1, "bob", "bob")
    svc.unshare(1, "alice", "bob")
    svc.unshare(1, "alice", "nobody")
    assert not svc.albums[1].can_view("bob")


def test_share_limit(svc):
    for i in range(20):
        svc.share(1, "alice", f"friend{i}")
    svc.share(1, "alice", "friend0")
    with pytest.raises(ValueError):
        svc.share(1, "alice", "one-too-many")


def test_rename_owner_only(svc):
    with pytest.raises(PermissionError):
        svc.rename(1, "bob", "Hacked")
    assert svc.albums[1].title == "Summer 2026"
    svc.rename(1, "alice", "Summer")
    assert svc.albums[1].title == "Summer"
    with pytest.raises(KeyError):
        svc.rename(99, "alice", "x")


def test_gallery_renders_in_name_order(svc):
    svc.upload(1, "alice", "a.png", b"png", "First", NOW)
    page = svc.render_gallery(1, "alice")
    assert page.startswith("<h1>Summer 2026</h1><p>by alice</p><ul>")
    assert page.index("a.png") < page.index("beach.jpg")
    assert '<img src="/albums/1/beach.jpg" alt="At the beach"><p>At the beach</p>' in page


def test_gallery_escapes_user_values(tmp_path):
    s = AlbumService(tmp_path)
    s.create_album("<b>eve</b>", "<script>alert(1)</script>")
    s.upload(1, "<b>eve</b>", "x.jpg", JPEG, '"><img src=x onerror=alert(1)>', NOW)
    page = s.render_gallery(1, "<b>eve</b>")
    assert "<script>" not in page and "onerror=alert(1)>" not in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page
    assert "&quot;&gt;&lt;img src=x onerror=alert(1)&gt;" in page
    assert "by &lt;b&gt;eve&lt;/b&gt;" in page


def test_gallery_hidden_from_strangers(svc):
    with pytest.raises(PermissionError):
        svc.render_gallery(1, "mallory")
    with pytest.raises(KeyError):
        svc.render_gallery(2, "alice")
