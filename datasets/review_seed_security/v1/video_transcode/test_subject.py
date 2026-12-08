from datetime import datetime, timedelta

import pytest

from subject import Transcoder

NOW = datetime(2026, 12, 1, 18, 0)


class FakeRunner:
    def __init__(self, error=None):
        self.calls = []
        self.error = error

    def __call__(self, args, check=False):
        self.calls.append((args, check))
        if self.error is not None:
            raise self.error


@pytest.fixture
def media(tmp_path):
    root = tmp_path / "media"
    (root / "uploads").mkdir(parents=True)
    for name in ("clip.mp4", "uploads/talk.mov", "my clip.mov", "a; rm -rf ~.mp4", "$(touch x).avi", "notes.txt"):
        (root / name).write_bytes(b"\x00\x00")
    (tmp_path / "secret.mp4").write_bytes(b"\x00")
    return root


@pytest.fixture
def runner():
    return FakeRunner()


@pytest.fixture
def tc(media, runner):
    return Transcoder(media, runner=runner)


def test_submit_creates_queued_job(tc, media):
    job = tc.submit("ana", "clip.mp4", "webm", 720, NOW)
    assert job.status == "queued"
    assert job.source == (media / "clip.mp4").resolve()
    assert job.target == (media / "out" / "clip_720p.webm").resolve()
    assert tc.jobs[job.id] is job


def test_job_ids_are_random_hex(tc):
    ids = {tc.submit(f"user{i}", "clip.mp4", "mp4", 360, NOW).id for i in range(50)}
    assert len(ids) == 50
    assert all(len(i) == 12 and all(c in "0123456789abcdef" for c in i) for i in ids)


def test_subfolder_source_is_allowed(tc, media):
    job = tc.submit("ana", "uploads/talk.mov", "mp4", 480, NOW)
    assert job.target == (media / "out" / "talk_480p.mp4").resolve()


@pytest.mark.parametrize("name", ["../secret.mp4", "uploads/../../secret.mp4"])
def test_sources_outside_media_folder_are_refused(tc, name):
    with pytest.raises(ValueError):
        tc.submit("ana", name, "mp4", 720, NOW)
    assert tc.jobs == {}


def test_absolute_source_outside_is_refused(tc, media):
    with pytest.raises(ValueError):
        tc.submit("ana", str(media.parent / "secret.mp4"), "mp4", 720, NOW)


def test_only_allowed_formats_heights_and_crf(tc):
    with pytest.raises(ValueError):
        tc.submit("ana", "clip.mp4", "gif", 720, NOW)
    with pytest.raises(ValueError):
        tc.submit("ana", "clip.mp4", "mp4", 721, NOW)
    with pytest.raises(ValueError):
        tc.submit("ana", "clip.mp4", "mp4", 720, NOW, crf=10)
    with pytest.raises(ValueError):
        tc.submit("ana", "notes.txt", "mp4", 720, NOW)


def test_missing_source(tc):
    with pytest.raises(FileNotFoundError):
        tc.submit("ana", "nope.mp4", "mp4", 720, NOW)


def test_queue_limit_per_user(tc):
    for _ in range(3):
        tc.submit("ana", "clip.mp4", "mp4", 360, NOW)
    with pytest.raises(ValueError):
        tc.submit("ana", "clip.mp4", "mp4", 360, NOW)
    tc.submit("ben", "clip.mp4", "mp4", 360, NOW)


def test_preview_plain_names(tc):
    job = tc.submit("ana", "clip.mp4", "mp4", 720, NOW)
    assert tc.preview_command(job.id) == (
        "ffmpeg -y -i clip.mp4 -vf scale=-2:720 -c:v libx264 -crf 23 out/clip_720p.mp4"
    )


def test_preview_quotes_spaces_and_shell_characters(tc):
    spaced = tc.submit("ana", "my clip.mov", "webm", 480, NOW, crf=30)
    assert tc.preview_command(spaced.id) == (
        "ffmpeg -y -i 'my clip.mov' -vf scale=-2:480 -c:v libvpx-vp9 -crf 30 'out/my clip_480p.webm'"
    )
    evil = tc.submit("ben", "a; rm -rf ~.mp4", "mp4", 360, NOW)
    assert " -i 'a; rm -rf ~.mp4' " in tc.preview_command(evil.id)
    sub = tc.submit("cy", "$(touch x).avi", "mkv", 360, NOW)
    assert tc.preview_command(sub.id).endswith("'out/$(touch x)_360p.mkv'")


def test_run_passes_argument_list(tc, runner, media):
    job = tc.submit("ana", "a; rm -rf ~.mp4", "mp4", 1080, NOW)
    assert tc.run(job.id, "ana") == "done"
    args, check = runner.calls[0]
    assert check is True
    assert args == [
        "ffmpeg", "-y", "-i", str((media / "a; rm -rf ~.mp4").resolve()),
        "-vf", "scale=-2:1080", "-c:v", "libx264", "-crf", "23",
        str((media / "out" / "a; rm -rf ~_1080p.mp4").resolve()),
    ]
    assert (media / "out").is_dir()


def test_run_twice_is_refused(tc, runner):
    job = tc.submit("ana", "clip.mp4", "mp4", 720, NOW)
    tc.run(job.id, "ana")
    with pytest.raises(ValueError):
        tc.run(job.id, "ana")
    assert len(runner.calls) == 1


def test_runner_failure_marks_job_failed(media):
    tc = Transcoder(media, runner=FakeRunner(error=FileNotFoundError("ffmpeg")))
    job = tc.submit("ana", "clip.mp4", "mp4", 720, NOW)
    assert tc.run(job.id, "ana") == "failed"
    assert job.status == "failed"


def test_other_user_cannot_run_or_cancel(tc, runner):
    job = tc.submit("ana", "clip.mp4", "mp4", 720, NOW)
    with pytest.raises(PermissionError):
        tc.run(job.id, "mallory")
    with pytest.raises(PermissionError):
        tc.cancel(job.id, "mallory")
    assert job.status == "queued"
    assert runner.calls == []


def test_cancel_and_unknown_job(tc):
    job = tc.submit("ana", "clip.mp4", "mp4", 720, NOW)
    tc.cancel(job.id, "ana")
    assert job.status == "cancelled"
    with pytest.raises(ValueError):
        tc.cancel(job.id, "ana")
    with pytest.raises(KeyError):
        tc.run("missing", "ana")


def test_jobs_for_sorted_by_creation(tc):
    late = tc.submit("ana", "clip.mp4", "mp4", 720, NOW + timedelta(hours=1))
    early = tc.submit("ana", "clip.mp4", "webm", 360, NOW)
    tc.submit("ben", "clip.mp4", "mp4", 720, NOW)
    assert tc.jobs_for("ana") == [early, late]
    assert tc.jobs_for("zoe") == []
