import hashlib
import zipfile

import pytest

from subject import ArchiveExtractor, PlannedMember, file_sha256


def make_zip(path, members, compression=zipfile.ZIP_STORED):
    with zipfile.ZipFile(path, "w", compression=compression) as zf:
        for name, data in members.items():
            zf.writestr(name, data)
    return path


@pytest.fixture
def target(tmp_path):
    return tmp_path / "out"


@pytest.fixture
def extractor(target):
    return ArchiveExtractor(target)


@pytest.fixture
def good_zip(tmp_path):
    return make_zip(tmp_path / "good.zip", {"readme.md": "# hi", "data/rows.csv": "a,b\n1,2\n"})


def test_target_for_inside_folder(extractor, target):
    assert extractor.target_for("readme.md") == target.resolve() / "readme.md"
    assert extractor.target_for("data/rows.csv") == target.resolve() / "data" / "rows.csv"
    assert extractor.target_for("data/../readme.md") == target.resolve() / "readme.md"


@pytest.mark.parametrize("name", ["../escape.txt", "sub/../../x.txt", "data/../../../etc/passwd"])
def test_target_for_rejects_traversal(extractor, name):
    with pytest.raises(ValueError):
        extractor.target_for(name)


def test_target_for_rejects_absolute(extractor, tmp_path):
    with pytest.raises(ValueError):
        extractor.target_for(str(tmp_path / "elsewhere.txt"))
    with pytest.raises(ValueError):
        extractor.target_for("/etc/passwd.txt")


def test_limits_must_be_positive(target):
    with pytest.raises(ValueError):
        ArchiveExtractor(target, max_members=0)
    with pytest.raises(ValueError):
        ArchiveExtractor(target, max_total_bytes=0)


def test_plan_lists_members_without_writing(extractor, good_zip, target):
    plan = extractor.plan(good_zip)
    assert plan == [
        PlannedMember("readme.md", target.resolve() / "readme.md", 4),
        PlannedMember("data/rows.csv", target.resolve() / "data" / "rows.csv", 8),
    ]
    assert not target.exists()


def test_extract_writes_files(extractor, good_zip, target):
    written = extractor.extract(good_zip)
    assert written == [target.resolve() / "readme.md", target.resolve() / "data" / "rows.csv"]
    assert (target / "data" / "rows.csv").read_text() == "a,b\n1,2\n"


def test_traversal_member_writes_nothing(extractor, tmp_path, target):
    archive = make_zip(tmp_path / "evil.zip", {"ok.txt": "fine", "../escape.txt": "pwned"})
    with pytest.raises(ValueError):
        extractor.extract(archive)
    assert not (tmp_path / "escape.txt").exists()
    assert not (target / "ok.txt").exists()


def test_absolute_member_is_refused(extractor, tmp_path):
    archive = make_zip(tmp_path / "abs.zip", {"/tmp/abs.txt": "x"})
    with pytest.raises(ValueError):
        extractor.plan(archive)


def test_file_type_allow_list(extractor, tmp_path):
    for name in ("run.sh", "app.exe", "page.html", "noext"):
        archive = make_zip(tmp_path / f"{name}.zip", {"ok.txt": "ok", name: "x"})
        with pytest.raises(ValueError):
            extractor.plan(archive)
    upper = make_zip(tmp_path / "upper.zip", {"PHOTO.JPG": "jpeg"})
    assert [m.name for m in extractor.plan(upper)] == ["PHOTO.JPG"]


def test_symlink_member_is_refused(extractor, tmp_path):
    info = zipfile.ZipInfo("link.txt")
    info.external_attr = (0o120777 << 16)
    with zipfile.ZipFile(tmp_path / "link.zip", "w") as zf:
        zf.writestr(info, "/etc/passwd")
    with pytest.raises(ValueError):
        extractor.plan(tmp_path / "link.zip")


def test_member_count_limit(target, tmp_path):
    archive = make_zip(tmp_path / "many.zip", {f"f{i}.txt": "x" for i in range(4)})
    with pytest.raises(ValueError):
        ArchiveExtractor(target, max_members=3).plan(archive)
    assert len(ArchiveExtractor(target, max_members=4).plan(archive)) == 4


def test_total_size_limit(target, tmp_path):
    archive = make_zip(tmp_path / "big.zip", {"a.txt": "x" * 600, "b.txt": "y" * 500})
    with pytest.raises(ValueError):
        ArchiveExtractor(target, max_total_bytes=1000).extract(archive)
    assert not target.exists()
    assert len(ArchiveExtractor(target, max_total_bytes=1100).plan(archive)) == 2


def test_compression_bomb_is_refused(extractor, tmp_path):
    archive = make_zip(tmp_path / "bomb.zip", {"zeros.txt": "0" * 2_000_000}, zipfile.ZIP_DEFLATED)
    with pytest.raises(ValueError):
        extractor.plan(archive)


def test_directory_entries_are_skipped(extractor, tmp_path):
    archive = make_zip(tmp_path / "dirs.zip", {"docs/": "", "docs/a.md": "a"})
    assert [m.name for m in extractor.plan(archive)] == ["docs/a.md"]


def test_duplicate_targets_are_refused(extractor, tmp_path):
    archive = make_zip(tmp_path / "dup.zip", {"a.txt": "1", "sub/../a.txt": "2"})
    with pytest.raises(ValueError):
        extractor.plan(archive)


def test_not_a_zip(extractor, tmp_path):
    fake = tmp_path / "fake.zip"
    fake.write_bytes(b"not a zip at all")
    with pytest.raises(ValueError):
        extractor.plan(fake)


def test_checksum_verification(extractor, good_zip, target):
    digest = hashlib.sha256(good_zip.read_bytes()).hexdigest()
    assert file_sha256(good_zip) == digest
    extractor.verify(good_zip, digest.upper())
    with pytest.raises(ValueError):
        extractor.verify(good_zip, "0" * 64)
    with pytest.raises(ValueError):
        extractor.verify(good_zip, "")
    with pytest.raises(ValueError):
        extractor.extract(good_zip, expected_sha256="f" * 64)
    assert not target.exists()
    assert len(extractor.extract(good_zip, expected_sha256=digest)) == 2


def test_manifest_parsing(extractor, tmp_path, good_zip):
    assert extractor.read_manifest(good_zip) == {}
    archive = make_zip(tmp_path / "m.zip", {"manifest.json": '{"case": "A-17", "files": 2}'})
    assert extractor.read_manifest(archive) == {"case": "A-17", "files": 2}


@pytest.mark.parametrize("text", ["__import__('os').getcwd()", "().__class__", "{'case': 1}", "[1, 2]"])
def test_manifest_rejects_non_json_objects(extractor, tmp_path, text):
    archive = make_zip(tmp_path / "m.zip", {"manifest.json": text})
    with pytest.raises(ValueError):
        extractor.read_manifest(archive)
