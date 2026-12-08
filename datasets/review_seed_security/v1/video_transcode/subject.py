"""Video transcode queue: users submit jobs that re-encode a file from the media folder.

Sources must live inside the media folder and have a suffix from
ALLOWED_INPUT_SUFFIXES; outputs are written to the "out" subfolder as
<stem>_<height>p.<format>. The target format picks the codec from
ALLOWED_FORMATS and the height must be one of ALLOWED_HEIGHTS. A user may have
at most MAX_ACTIVE_JOBS queued jobs. Jobs run ffmpeg through an injected runner
with an argument list; a shell-safe preview of the same command is available
for the admin log. Only the owner of a job may run or cancel it.
"""

from __future__ import annotations

import secrets
import shlex
import subprocess
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

ALLOWED_FORMATS = {"mp4": "libx264", "mkv": "libx264", "webm": "libvpx-vp9"}
ALLOWED_INPUT_SUFFIXES = frozenset({".mp4", ".mov", ".mkv", ".webm", ".avi"})
ALLOWED_HEIGHTS = (360, 480, 720, 1080)
MIN_CRF, MAX_CRF, DEFAULT_CRF = 18, 40, 23
MAX_ACTIVE_JOBS = 3
JOB_ID_BYTES = 6
OUTPUT_FOLDER = "out"
FFMPEG = "ffmpeg"


@dataclass
class TranscodeJob:
    id: str
    owner: str
    source: Path
    target: Path
    fmt: str
    height: int
    crf: int
    created_at: datetime
    status: str = "queued"


class Transcoder:
    """Queue of transcode jobs over one media folder."""

    def __init__(self, media_root: str | Path, runner: Callable = subprocess.run) -> None:
        self.root = Path(media_root).resolve()
        self.runner = runner
        self.jobs: dict[str, TranscodeJob] = {}

    def _path_for(self, name: str) -> Path:
        path = (self.root / name).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError(f"{name!r} is outside the media folder")
        return path

    def _job_of(self, job_id: str, user: str) -> TranscodeJob:
        job = self.jobs.get(job_id)
        if job is None:
            raise KeyError(job_id)
        if job.owner != user:
            raise PermissionError("only the owner can manage a transcode job")
        return job

    def _active_count(self, owner: str) -> int:
        return sum(1 for job in self.jobs.values() if job.owner == owner and job.status == "queued")

    def submit(self, owner: str, source_name: str, fmt: str, height: int, now: datetime,
               crf: int = DEFAULT_CRF) -> TranscodeJob:
        """Queue a job converting source_name to fmt at height and return it.

        Raises ValueError for a format, height, crf or input suffix that is not
        allowed, a source outside the media folder, or an owner already at
        MAX_ACTIVE_JOBS queued jobs; FileNotFoundError when the source is missing.
        """
        if fmt not in ALLOWED_FORMATS:
            raise ValueError(f"format {fmt!r} is not supported")
        if height not in ALLOWED_HEIGHTS:
            raise ValueError(f"height {height} is not supported")
        if not MIN_CRF <= crf <= MAX_CRF:
            raise ValueError("crf out of range")
        if self._active_count(owner) >= MAX_ACTIVE_JOBS:
            raise ValueError("too many queued jobs")
        source = self._path_for(source_name)
        if source.suffix.lower() not in ALLOWED_INPUT_SUFFIXES:
            raise ValueError(f"{source.suffix!r} files cannot be transcoded")
        if not source.is_file():
            raise FileNotFoundError(source_name)
        target = self._path_for(f"{OUTPUT_FOLDER}/{source.stem}_{height}p.{fmt}")
        job = TranscodeJob(secrets.token_hex(JOB_ID_BYTES), owner, source, target, fmt, height, crf, now)
        self.jobs[job.id] = job
        return job

    def preview_command(self, job_id: str) -> str:
        """Return the shell command of a job with every path quoted by shlex.quote.

        Paths are shown relative to the media folder. Raises KeyError for an unknown job.
        """
        job = self.jobs[job_id]
        source = job.source.relative_to(self.root).as_posix()
        target = job.target.relative_to(self.root).as_posix()
        codec = ALLOWED_FORMATS[job.fmt]
        return (
            f"{FFMPEG} -y -i {shlex.quote(source)} -vf scale=-2:{job.height} "
            f"-c:v {codec} -crf {job.crf} {shlex.quote(target)}"
        )

    def run(self, job_id: str, user: str) -> str:
        """Run a queued job through the runner and return its new status.

        The status becomes "done", or "failed" when the runner raises OSError or
        CalledProcessError. Raises KeyError for an unknown job, PermissionError
        when user is not the owner and ValueError when the job is not queued.
        """
        job = self._job_of(job_id, user)
        if job.status != "queued":
            raise ValueError(f"job is {job.status}")
        job.target.parent.mkdir(parents=True, exist_ok=True)
        codec = ALLOWED_FORMATS[job.fmt]
        try:
            self.runner(
                [FFMPEG, "-y", "-i", str(job.source), "-vf", f"scale=-2:{job.height}",
                 "-c:v", codec, "-crf", str(job.crf), str(job.target)],
                check=True,
            )
        except (OSError, subprocess.CalledProcessError):
            job.status = "failed"
            return job.status
        job.status = "done"
        return job.status

    def cancel(self, job_id: str, user: str) -> None:
        """Cancel a queued job.

        Raises KeyError for an unknown job, PermissionError when user is not the
        owner and ValueError when the job already ran.
        """
        job = self._job_of(job_id, user)
        if job.status != "queued":
            raise ValueError(f"job is {job.status}")
        job.status = "cancelled"

    def jobs_for(self, owner: str) -> list[TranscodeJob]:
        """Return the jobs of one owner, oldest first."""
        mine = [job for job in self.jobs.values() if job.owner == owner]
        return sorted(mine, key=lambda job: job.created_at)
