"""Backup jobs: tar archives of folders under a data root, run through an injected runner.

A job belongs to the user who created it and backs up one existing folder
under the data root (never the archive folder itself). Job names are 1 to
MAX_JOB_NAME letters, digits, dashes or underscores, unique per user, and a
user has at most MAX_JOBS_PER_USER jobs. Running a job writes
<root>/ARCHIVE_DIR/<owner>/<name>-YYYYmmdd-HHMM.tar.gz; only the newest
KEEP_ARCHIVES archives of a job are kept and older files are deleted. Only
the owner can run, list, restore or remove a job. Restores unpack into a
folder that must also be under the root. Commands are argument lists given
to the runner (subprocess.run by default), never shell strings.
"""

from __future__ import annotations

import re
import secrets
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

ARCHIVE_DIR = "_archives"
KEEP_ARCHIVES = 3
MAX_JOB_NAME = 40
MAX_JOBS_PER_USER = 10
JOB_ID_BYTES = 6
NAME_PATTERN = re.compile(r"[A-Za-z0-9_-]+")


@dataclass
class BackupJob:
    job_id: str
    owner: str
    name: str
    source: str
    archives: list[str] = field(default_factory=list)


class BackupManager:
    """Backup jobs of many users over one data root."""

    def __init__(self, root: str | Path, runner: Callable[..., object] = subprocess.run) -> None:
        self.root = Path(root).resolve()
        self.runner = runner
        self.jobs: dict[str, BackupJob] = {}

    def _path_for(self, name: str) -> Path:
        path = (self.root / name).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError(f"{name!r} is outside the data folder")
        return path

    def _archive_folder(self, owner: str) -> Path:
        return self._path_for(f"{ARCHIVE_DIR}/{owner}")

    def _job_for(self, user: str, job_id: str) -> BackupJob:
        job = self.jobs[job_id]
        if job.owner != user:
            raise PermissionError("only the owner of a backup job can use it")
        return job

    def add_job(self, user: str, name: str, source: str) -> BackupJob:
        """Register a job that backs up the folder source (relative to the root).

        Raises ValueError for an invalid or repeated name, a source outside the
        root, the root itself or inside the archive folder, or when user already
        has MAX_JOBS_PER_USER jobs; NotADirectoryError when source is no folder.
        """
        if len(name) > MAX_JOB_NAME or not NAME_PATTERN.fullmatch(name):
            raise ValueError(f"invalid job name {name!r}")
        mine = self.jobs_for(user)
        if len(mine) >= MAX_JOBS_PER_USER or any(job.name == name for job in mine):
            raise ValueError("job name taken or too many jobs")
        path = self._path_for(source)
        if path == self.root or path.is_relative_to(self._path_for(ARCHIVE_DIR)):
            raise ValueError("cannot back up the root or the archive folder")
        if not path.is_dir():
            raise NotADirectoryError(source)
        job_id = secrets.token_hex(JOB_ID_BYTES)
        job = BackupJob(job_id, user, name, path.relative_to(self.root).as_posix())
        self.jobs[job_id] = job
        return job

    def jobs_for(self, user: str) -> list[BackupJob]:
        """Return the jobs of user sorted by name."""
        return sorted((job for job in self.jobs.values() if job.owner == user), key=lambda j: j.name)

    def run_job(self, user: str, job_id: str, now: datetime) -> Path:
        """Archive the job's folder with tar and return the archive path.

        The runner gets ["tar", "-czf", <archive>, "-C", <root>, <source>]
        with check=True. Raises KeyError for an unknown job and PermissionError
        when user is not its owner. Old archives beyond KEEP_ARCHIVES are deleted.
        """
        job = self._job_for(user, job_id)
        folder = self._archive_folder(job.owner)
        folder.mkdir(parents=True, exist_ok=True)
        archive = folder / f"{job.name}-{now:%Y%m%d-%H%M}.tar.gz"
        self.runner(["tar", "-czf", str(archive), "-C", str(self.root), job.source], check=True)
        if archive.name not in job.archives:
            job.archives.append(archive.name)
        self._prune(job, folder)
        return archive

    def _prune(self, job: BackupJob, folder: Path) -> None:
        while len(job.archives) > KEEP_ARCHIVES:
            oldest = job.archives.pop(0)
            (folder / oldest).unlink(missing_ok=True)

    def list_archive(self, user: str, job_id: str, archive_name: str) -> list[str]:
        """Return the member names of one of the job's archives (from `tar -tzf`).

        Raises KeyError for an unknown job or archive and PermissionError when
        user is not the owner.
        """
        job = self._job_for(user, job_id)
        if archive_name not in job.archives:
            raise KeyError(archive_name)
        archive = self._archive_folder(job.owner) / archive_name
        result = self.runner(["tar", "-tzf", str(archive)], check=True, capture_output=True, text=True)
        return [line for line in result.stdout.splitlines() if line]

    def restore(self, user: str, job_id: str, archive_name: str, target: str) -> Path:
        """Unpack one of the job's archives into target (relative to the root) and return it.

        Raises KeyError for an unknown job or archive, PermissionError when user
        is not the owner and ValueError when target is outside the root or
        inside the archive folder. The target folder is created when missing.
        """
        job = self._job_for(user, job_id)
        if archive_name not in job.archives:
            raise KeyError(archive_name)
        dest = self._path_for(target)
        if dest.is_relative_to(self._path_for(ARCHIVE_DIR)):
            raise ValueError("cannot restore into the archive folder")
        dest.mkdir(parents=True, exist_ok=True)
        archive = self._archive_folder(job.owner) / archive_name
        self.runner(["tar", "-xzf", str(archive), "-C", str(dest), "--no-same-owner"], check=True)
        return dest

    def remove_job(self, user: str, job_id: str) -> None:
        """Delete a job and its archive files. Raises KeyError or PermissionError as run_job does."""
        job = self._job_for(user, job_id)
        folder = self._archive_folder(job.owner)
        for name in job.archives:
            (folder / name).unlink(missing_ok=True)
        del self.jobs[job_id]
