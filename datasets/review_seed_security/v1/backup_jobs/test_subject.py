from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from subject import BackupManager

NOW = datetime(2026, 12, 1, 2, 30)


class FakeRunner:
    """Records every command; creates the archive file for -czf, lists for -tzf."""

    def __init__(self, listing="docs/a.txt\ndocs/b.txt\n"):
        self.calls = []
        self.listing = listing

    def __call__(self, args, **kwargs):
        self.calls.append((args, kwargs))
        if args[:2] == ["tar", "-czf"]:
            Path(args[2]).write_bytes(b"archive")
        return SimpleNamespace(returncode=0, stdout=self.listing)


@pytest.fixture
def data(tmp_path):
    root = tmp_path / "data"
    (root / "docs").mkdir(parents=True)
    (root / "photos" / "2026").mkdir(parents=True)
    return root


@pytest.fixture
def runner():
    return FakeRunner()


@pytest.fixture
def mgr(data, runner):
    return BackupManager(data, runner=runner)


def test_add_job(mgr):
    job = mgr.add_job("ana", "docs-nightly", "docs")
    assert (job.owner, job.name, job.source, job.archives) == ("ana", "docs-nightly", "docs", [])
    assert len(job.job_id) == 12 and set(job.job_id) <= set("0123456789abcdef")
    assert mgr.add_job("ana", "photos", "photos/./2026").source == "photos/2026"


def test_job_ids_are_unique(mgr):
    ids = {mgr.add_job(f"u{i}", "docs", "docs").job_id for i in range(50)}
    assert len(ids) == 50


@pytest.mark.parametrize("source", ["../escape", "docs/../../x", "photos/../../.."])
def test_source_outside_root_is_refused(mgr, source):
    with pytest.raises(ValueError):
        mgr.add_job("ana", "bad", source)
    assert mgr.jobs == {}


def test_absolute_source_is_refused(mgr, tmp_path):
    (tmp_path / "elsewhere").mkdir()
    with pytest.raises(ValueError):
        mgr.add_job("ana", "bad", str(tmp_path / "elsewhere"))


def test_root_archive_and_missing_sources(mgr, data):
    (data / "_archives" / "ana").mkdir(parents=True)
    for source in (".", "", "_archives", "_archives/ana"):
        with pytest.raises(ValueError):
            mgr.add_job("ana", "bad", source)
    with pytest.raises(NotADirectoryError):
        mgr.add_job("ana", "bad", "missing")


def test_job_name_rules(mgr):
    for name in ("", "has space", "a;b", "x" * 41, "../up"):
        with pytest.raises(ValueError):
            mgr.add_job("ana", name, "docs")
    mgr.add_job("ana", "x" * 40, "docs")
    with pytest.raises(ValueError):
        mgr.add_job("ana", "x" * 40, "docs")
    assert mgr.add_job("bob", "x" * 40, "docs").owner == "bob"


def test_job_limit_per_user(mgr):
    for i in range(10):
        mgr.add_job("ana", f"j{i}", "docs")
    with pytest.raises(ValueError):
        mgr.add_job("ana", "j10", "docs")
    assert [j.name for j in mgr.jobs_for("ana")][:3] == ["j0", "j1", "j2"]
    assert mgr.jobs_for("bob") == []


def test_run_job_builds_argument_list(mgr, runner, data):
    job = mgr.add_job("ana", "docs", "docs")
    archive = mgr.run_job("ana", job.job_id, NOW)
    expected = data.resolve() / "_archives" / "ana" / "docs-20261201-0230.tar.gz"
    assert archive == expected
    assert runner.calls == [
        (["tar", "-czf", str(expected), "-C", str(data.resolve()), "docs"], {"check": True})
    ]
    assert job.archives == ["docs-20261201-0230.tar.gz"]


def test_odd_folder_name_stays_one_argument(mgr, runner, data):
    (data / "a; rm -rf ~").mkdir()
    job = mgr.add_job("ana", "odd", "a; rm -rf ~")
    mgr.run_job("ana", job.job_id, NOW)
    args = runner.calls[0][0]
    assert args[-1] == "a; rm -rf ~"
    assert len(args) == 6


def test_other_user_cannot_run_or_remove(mgr, runner):
    job = mgr.add_job("ana", "docs", "docs")
    with pytest.raises(PermissionError):
        mgr.run_job("bob", job.job_id, NOW)
    with pytest.raises(PermissionError):
        mgr.remove_job("bob", job.job_id)
    assert runner.calls == []
    assert job.job_id in mgr.jobs
    with pytest.raises(KeyError):
        mgr.run_job("ana", "nope", NOW)


def test_only_newest_archives_are_kept(mgr, data):
    job = mgr.add_job("ana", "docs", "docs")
    for day in range(5):
        mgr.run_job("ana", job.job_id, NOW + timedelta(days=day))
    folder = data / "_archives" / "ana"
    assert job.archives == [
        "docs-20261203-0230.tar.gz",
        "docs-20261204-0230.tar.gz",
        "docs-20261205-0230.tar.gz",
    ]
    assert sorted(p.name for p in folder.iterdir()) == job.archives


def test_same_minute_run_is_not_recorded_twice(mgr):
    job = mgr.add_job("ana", "docs", "docs")
    mgr.run_job("ana", job.job_id, NOW)
    mgr.run_job("ana", job.job_id, NOW + timedelta(seconds=20))
    assert job.archives == ["docs-20261201-0230.tar.gz"]


def test_list_archive(mgr, runner, data):
    job = mgr.add_job("ana", "docs", "docs")
    archive = mgr.run_job("ana", job.job_id, NOW)
    assert mgr.list_archive("ana", job.job_id, archive.name) == ["docs/a.txt", "docs/b.txt"]
    assert runner.calls[-1] == (
        ["tar", "-tzf", str(archive)],
        {"check": True, "capture_output": True, "text": True},
    )
    with pytest.raises(KeyError):
        mgr.list_archive("ana", job.job_id, "../../secret.tar.gz")
    with pytest.raises(PermissionError):
        mgr.list_archive("bob", job.job_id, archive.name)


def test_restore_into_root(mgr, runner, data):
    job = mgr.add_job("ana", "docs", "docs")
    archive = mgr.run_job("ana", job.job_id, NOW)
    dest = mgr.restore("ana", job.job_id, archive.name, "restored/today")
    assert dest == data.resolve() / "restored" / "today"
    assert dest.is_dir()
    assert runner.calls[-1][0] == ["tar", "-xzf", str(archive), "-C", str(dest), "--no-same-owner"]


def test_restore_target_must_stay_inside(mgr, runner, tmp_path):
    job = mgr.add_job("ana", "docs", "docs")
    archive = mgr.run_job("ana", job.job_id, NOW)
    for target in ("../out", "docs/../../out", str(tmp_path / "out"), "_archives/ana"):
        with pytest.raises(ValueError):
            mgr.restore("ana", job.job_id, archive.name, target)
    assert not (tmp_path / "out").exists()
    with pytest.raises(PermissionError):
        mgr.restore("bob", job.job_id, archive.name, "restored")
    assert len(runner.calls) == 1


def test_remove_job_deletes_archives(mgr, data):
    job = mgr.add_job("ana", "docs", "docs")
    archive = mgr.run_job("ana", job.job_id, NOW)
    mgr.remove_job("ana", job.job_id)
    assert not archive.exists()
    assert mgr.jobs_for("ana") == []
