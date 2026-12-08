import json
import shlex

import pytest

from subject import ThumbnailBuilder, resolve_width


class FakeRunner:
    def __init__(self):
        self.calls = []

    def __call__(self, command, **kwargs):
        self.calls.append((command, kwargs))


@pytest.fixture
def uploads(tmp_path):
    root = tmp_path / "uploads"
    (root / "albums").mkdir(parents=True)
    (root / "albums" / "cat.png").write_bytes(b"png")
    (root / "dog.JPG").write_bytes(b"jpg")
    return root


@pytest.fixture
def builder(uploads):
    return ThumbnailBuilder(uploads)


def expected(builder, src, dst, width):
    return (
        f"convert {shlex.quote(src)} -auto-orient -thumbnail {width}x{width} "
        f"-strip -quality 82 {shlex.quote(dst)}"
    )


def test_resolve_width():
    assert resolve_width("small") == 64
    assert resolve_width("medium") == 256
    assert resolve_width("large") == 1024
    assert resolve_width(16) == 16
    assert resolve_width(2048) == 2048
    for bad in ("huge", "Small", 15, 2049, 0, True, 64.0, None):
        with pytest.raises(ValueError):
            resolve_width(bad)


def test_thumb_path(builder, uploads):
    root = uploads.resolve()
    assert builder.thumb_path("albums/cat.png", 256) == root / "thumbs" / "albums" / "cat-256.jpg"
    assert builder.thumb_path("dog.JPG", 64) == root / "thumbs" / "dog-64.jpg"


def test_command_for_plain_name(builder, uploads):
    root = uploads.resolve()
    src = (root / "albums" / "cat.png").as_posix()
    dst = (root / "thumbs" / "albums" / "cat-256.jpg").as_posix()
    assert builder.command("albums/cat.png", "medium") == expected(builder, src, dst, 256)


def test_hostile_file_name_is_quoted(builder, uploads):
    name = "my cat; $(rm -rf ~) `id`.png"
    (uploads / name).write_bytes(b"png")
    root = uploads.resolve()
    command = builder.command(name, 100)
    src = (root / name).as_posix()
    dst = (root / "thumbs" / "my cat; $(rm -rf ~) `id`-100.jpg").as_posix()
    assert command == expected(builder, src, dst, 100)
    assert shlex.split(command)[1] == src
    assert shlex.split(command)[-1] == dst
    assert len(shlex.split(command)) == 9


@pytest.mark.parametrize("name", ["../escape.png", "albums/../../x.png", "albums/../../../etc/passwd.png"])
def test_sources_outside_uploads_are_refused(builder, name):
    with pytest.raises(ValueError):
        builder.command(name, "small")


def test_absolute_source_is_refused(builder, tmp_path):
    outside = tmp_path / "outside.png"
    outside.write_bytes(b"png")
    with pytest.raises(ValueError):
        builder.command(str(outside), "small")


def test_extension_allow_list(builder, uploads):
    for name in ("notes.txt", "shell.sh", "image.svg", "noext"):
        (uploads / name).write_bytes(b"x")
        with pytest.raises(ValueError):
            builder.source_path(name)
    assert builder.source_path("dog.JPG").name == "dog.JPG"


def test_missing_source(builder):
    with pytest.raises(FileNotFoundError):
        builder.source_path("albums/none.png")
    with pytest.raises(FileNotFoundError):
        builder.source_path("albums.png")


def test_source_size_limit(builder, uploads):
    with open(uploads / "big.png", "wb") as handle:
        handle.truncate(20 * 1024 * 1024 + 1)
    with open(uploads / "edge.png", "wb") as handle:
        handle.truncate(20 * 1024 * 1024)
    with pytest.raises(ValueError):
        builder.source_path("big.png")
    assert builder.source_path("edge.png").name == "edge.png"


def test_thumbnails_are_not_sources(builder, uploads):
    (uploads / "thumbs").mkdir()
    (uploads / "thumbs" / "dog-64.jpg").write_bytes(b"jpg")
    with pytest.raises(ValueError):
        builder.source_path("thumbs/dog-64.jpg")


def test_generate_needs_runner(builder):
    with pytest.raises(RuntimeError):
        builder.generate("dog.JPG", "small")


def test_generate_passes_command_to_runner(uploads):
    runner = FakeRunner()
    builder = ThumbnailBuilder(uploads, runner=runner)
    dst = builder.generate("albums/cat.png", "large")
    assert dst == uploads.resolve() / "thumbs" / "albums" / "cat-1024.jpg"
    assert dst.parent.is_dir()
    assert runner.calls == [(builder.command("albums/cat.png", "large"), {"shell": True, "check": True})]


def test_generate_refuses_bad_input_before_running(uploads):
    runner = FakeRunner()
    builder = ThumbnailBuilder(uploads, runner=runner)
    for name, size in (("../x.png", "small"), ("dog.JPG", "giant"), ("dog.JPG", 4096)):
        with pytest.raises(ValueError):
            builder.generate(name, size)
    assert runner.calls == []
    assert not (uploads / "thumbs").exists()


def test_plan_batch(builder):
    manifest = json.dumps([{"file": "dog.JPG", "size": "small"}, {"file": "albums/cat.png", "size": 300}])
    plans = builder.plan_batch(manifest)
    assert plans == [builder.command("dog.JPG", "small"), builder.command("albums/cat.png", 300)]
    assert builder.plan_batch("[]") == []


def test_plan_batch_rejects_code_and_bad_shapes(builder):
    bad = [
        "__import__('os').getcwd()",
        "().__class__",
        "",
        json.dumps({"file": "dog.JPG", "size": "small"}),
        json.dumps([{"file": "dog.JPG"}]),
        json.dumps([{"file": 5, "size": "small"}]),
        json.dumps(["dog.JPG"]),
        json.dumps([{"file": "dog.JPG", "size": "small"}] * 51),
        json.dumps([{"file": "dog.JPG", "size": "small"}, {"file": "../x.png", "size": "small"}]),
    ]
    for manifest in bad:
        with pytest.raises(ValueError):
            builder.plan_batch(manifest)
    assert len(builder.plan_batch(json.dumps([{"file": "dog.JPG", "size": "small"}] * 50))) == 50


def test_existing_thumbnails(uploads):
    builder = ThumbnailBuilder(uploads, runner=FakeRunner())
    assert builder.existing_thumbnails("albums/cat.png") == []
    folder = builder.generate("albums/cat.png", "small").parent
    (folder / "cat-64.jpg").write_bytes(b"t")
    (folder / "cat-256.jpg").write_bytes(b"t")
    (folder / "dog-64.jpg").write_bytes(b"t")
    assert builder.existing_thumbnails("albums/cat.png") == ["cat-256.jpg", "cat-64.jpg"]
