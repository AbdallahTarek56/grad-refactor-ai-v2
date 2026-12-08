import string
from datetime import datetime
from types import SimpleNamespace

import pytest

from subject import PrintJob, PrintQueue

NOW = datetime(2026, 12, 1, 9, 30)


class FakeRunner:
    def __init__(self, stdout="request id is office-42 (1 file(s))"):
        self.calls = []
        self.stdout = stdout

    def __call__(self, args, **kwargs):
        self.calls.append((args, kwargs))
        return SimpleNamespace(stdout=self.stdout, returncode=0)


@pytest.fixture
def runner():
    return FakeRunner()


@pytest.fixture
def queue(tmp_path, runner):
    q = PrintQueue(tmp_path / "spool", ["office", "colour"], operators=("it-desk",), runner=runner)
    q.spool("report.pdf", b"%PDF-1.7 report")
    return q


def test_needs_a_printer(tmp_path):
    with pytest.raises(ValueError):
        PrintQueue(tmp_path, [])


def test_spool_writes_inside_folder(queue, tmp_path):
    path = queue.spool("team/minutes.txt", b"minutes")
    assert path == (tmp_path / "spool" / "team" / "minutes.txt").resolve()
    assert path.read_bytes() == b"minutes"


@pytest.mark.parametrize("name", ["../escape.txt", "sub/../../x", "team/../../../etc/passwd"])
def test_spool_rejects_names_outside_folder(queue, tmp_path, name):
    with pytest.raises(ValueError):
        queue.spool(name, b"data")
    assert not (tmp_path / "escape.txt").exists()


def test_spool_rejects_absolute_path(queue, tmp_path):
    with pytest.raises(ValueError):
        queue.spool(str(tmp_path / "outside.txt"), b"data")
    assert not (tmp_path / "outside.txt").exists()


def test_spool_size_limits(queue):
    with pytest.raises(ValueError):
        queue.spool("empty.txt", b"")
    with pytest.raises(ValueError):
        queue.spool("huge.bin", b"x" * (20 * 1024 * 1024 + 1))


def test_submit_builds_lp_argument_list(queue, runner, tmp_path):
    job = queue.submit("amira", "office", "report.pdf", 2, NOW, sides="two-sided-long-edge")
    args, kwargs = runner.calls[0]
    path = str((tmp_path / "spool" / "report.pdf").resolve())
    assert args == ["lp", "-d", "office", "-n", "2", "-o", "sides=two-sided-long-edge", "-t", job.job_id, "--", path]
    assert kwargs["check"] is True
    assert job.request_id == "office-42"
    assert job.status == "queued"


def test_file_name_with_shell_characters_stays_one_argument(queue, runner):
    queue.spool("a; rm -rf ~.txt", b"text")
    queue.submit("amira", "office", "a; rm -rf ~.txt", 1, NOW)
    args = runner.calls[0][0]
    assert args[-1].endswith("a; rm -rf ~.txt")
    assert len(args) == 11


def test_job_ids_are_random_hex(queue):
    ids = {queue.submit("amira", "office", "report.pdf", 1, NOW).job_id for _ in range(50)}
    assert len(ids) == 50
    assert all(len(i) == 16 and set(i) <= set(string.hexdigits.lower()) for i in ids)


def test_submit_validation(queue):
    with pytest.raises(ValueError):
        queue.submit("amira", "office", "report.pdf", 0, NOW)
    with pytest.raises(ValueError):
        queue.submit("amira", "office", "report.pdf", 51, NOW)
    with pytest.raises(ValueError):
        queue.submit("amira", "office", "report.pdf", 1, NOW, sides="both")
    with pytest.raises(KeyError):
        queue.submit("amira", "basement", "report.pdf", 1, NOW)
    with pytest.raises(FileNotFoundError):
        queue.submit("amira", "office", "missing.pdf", 1, NOW)


def test_submit_refuses_document_outside_spool(queue, runner):
    with pytest.raises(ValueError):
        queue.submit("amira", "office", "../../secret.pdf", 1, NOW)
    assert runner.calls == []


def test_unexpected_lp_output(tmp_path):
    q = PrintQueue(tmp_path, ["office"], runner=FakeRunner(stdout="lp: error"))
    q.spool("a.txt", b"a")
    with pytest.raises(RuntimeError):
        q.submit("amira", "office", "a.txt", 1, NOW)
    assert q.jobs == {}


def test_owner_can_cancel(queue, runner):
    job = queue.submit("amira", "office", "report.pdf", 1, NOW)
    queue.cancel(job.job_id, "amira")
    assert runner.calls[-1][0] == ["cancel", "office-42"]
    assert job.status == "cancelled"
    with pytest.raises(ValueError):
        queue.cancel(job.job_id, "amira")


def test_other_user_cannot_cancel(queue, runner):
    job = queue.submit("amira", "office", "report.pdf", 1, NOW)
    with pytest.raises(PermissionError):
        queue.cancel(job.job_id, "bilal")
    assert job.status == "queued"
    assert len(runner.calls) == 1


def test_operator_can_cancel(queue):
    job = queue.submit("amira", "office", "report.pdf", 1, NOW)
    queue.cancel(job.job_id, "it-desk")
    assert queue.get(job.job_id).status == "cancelled"


def test_move_job(queue, runner):
    job = queue.submit("amira", "office", "report.pdf", 3, NOW)
    queue.move(job.job_id, "amira", "colour")
    assert runner.calls[-1][0] == ["lpmove", "office-42", "colour"]
    assert job.printer == "colour"
    with pytest.raises(ValueError):
        queue.move(job.job_id, "amira", "colour")
    with pytest.raises(KeyError):
        queue.move(job.job_id, "amira", "roof")


def test_other_user_cannot_move(queue):
    job = queue.submit("amira", "office", "report.pdf", 1, NOW)
    with pytest.raises(PermissionError):
        queue.move(job.job_id, "bilal", "colour")
    assert job.printer == "office"


def test_printed_job_cannot_be_cancelled(queue):
    job = queue.submit("amira", "office", "report.pdf", 1, NOW)
    queue.mark_printed(job.job_id)
    with pytest.raises(ValueError):
        queue.cancel(job.job_id, "amira")


def test_jobs_for_and_pages_waiting(queue):
    later = datetime(2026, 12, 1, 10, 0)
    second = queue.submit("amira", "office", "report.pdf", 4, later)
    first = queue.submit("amira", "office", "report.pdf", 2, NOW)
    queue.submit("bilal", "colour", "report.pdf", 1, NOW)
    assert queue.jobs_for("amira") == [first, second]
    assert queue.pages_waiting("office") == 6
    queue.cancel(first.job_id, "amira")
    assert queue.pages_waiting("office") == 4
    assert isinstance(second, PrintJob)


def test_unknown_job(queue):
    with pytest.raises(KeyError):
        queue.get("nope")
    with pytest.raises(KeyError):
        queue.cancel("nope", "amira")
