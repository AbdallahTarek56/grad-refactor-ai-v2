"""Office print queue: spooling documents, sending them to printers with lp, cancelling jobs.

Rules of the application:
- Documents live in one spool folder. A document name may contain subfolders but must
  resolve to a file inside that folder; anything else is refused with ValueError.
- A spooled document may hold at most MAX_DOCUMENT_BYTES bytes.
- Jobs go to one of the configured printers. The `lp` command is built as an argument
  list and handed to an injected runner (subprocess.run in production), never a shell.
- `lp` answers "request id is <printer>-<n> (1 file(s))"; that request id is kept so the
  job can later be cancelled with `cancel` or moved with `lpmove`.
- Every job gets a random id of JOB_ID_BYTES bytes (hex) used in the job title.
- Only the user who submitted a job, or an operator, may cancel or move it, and only
  while it is still queued.
"""

from __future__ import annotations

import re
import secrets
import subprocess
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

MAX_COPIES = 50
MAX_DOCUMENT_BYTES = 20 * 1024 * 1024
JOB_ID_BYTES = 8
SIDES = ("one-sided", "two-sided-long-edge", "two-sided-short-edge")
REQUEST_ID = re.compile(r"request id is (\S+)")


@dataclass
class PrintJob:
    job_id: str
    owner: str
    printer: str
    path: Path
    copies: int
    submitted_at: datetime
    request_id: str
    status: str = "queued"


class PrintQueue:
    """Print jobs of one office, sent to a fixed set of printers."""

    def __init__(
        self,
        spool_dir: str | Path,
        printers: list[str],
        operators: tuple[str, ...] = (),
        runner: Callable[..., Any] = subprocess.run,
    ) -> None:
        if not printers:
            raise ValueError("at least one printer is needed")
        self.root = Path(spool_dir).resolve()
        self.printers = set(printers)
        self.operators = set(operators)
        self.runner = runner
        self.jobs: dict[str, PrintJob] = {}

    def _path_for(self, name: str) -> Path:
        path = (self.root / name).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError(f"{name!r} is outside the spool folder")
        return path

    def _require_owner(self, job: PrintJob, user: str) -> None:
        if job.owner != user and user not in self.operators:
            raise PermissionError("only the job owner or an operator can change a job")

    def _queued_job(self, job_id: str, user: str) -> PrintJob:
        job = self.get(job_id)
        self._require_owner(job, user)
        if job.status != "queued":
            raise ValueError(f"job {job_id} is already {job.status}")
        return job

    def spool(self, name: str, data: bytes) -> Path:
        """Write data to the spool folder under name and return the file path.

        Raises ValueError for an empty document, one larger than MAX_DOCUMENT_BYTES,
        or a name that resolves outside the spool folder. Missing subfolders are created.
        """
        if not data:
            raise ValueError("document is empty")
        if len(data) > MAX_DOCUMENT_BYTES:
            raise ValueError("document is too large to print")
        path = self._path_for(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def submit(
        self, owner: str, printer: str, name: str, copies: int, now: datetime, sides: str = "one-sided"
    ) -> PrintJob:
        """Send a spooled document to a printer with lp and return the queued job.

        copies must be 1..MAX_COPIES and sides one of SIDES (ValueError). An unknown
        printer raises KeyError, a name outside the spool folder ValueError and a
        missing document FileNotFoundError. lp output without a request id raises
        RuntimeError.
        """
        if not 1 <= copies <= MAX_COPIES:
            raise ValueError(f"copies must be between 1 and {MAX_COPIES}")
        if sides not in SIDES:
            raise ValueError(f"unknown sides option {sides!r}")
        if printer not in self.printers:
            raise KeyError(printer)
        path = self._path_for(name)
        if not path.is_file():
            raise FileNotFoundError(name)
        job_id = secrets.token_hex(JOB_ID_BYTES)
        result = self.runner(
            ["lp", "-d", printer, "-n", str(copies), "-o", f"sides={sides}", "-t", job_id, "--", str(path)],
            check=True,
            capture_output=True,
            text=True,
        )
        job = PrintJob(job_id, owner, printer, path, copies, now, _request_id(result.stdout))
        self.jobs[job_id] = job
        return job

    def get(self, job_id: str) -> PrintJob:
        """Return the job with this id; an unknown id raises KeyError."""
        return self.jobs[job_id]

    def cancel(self, job_id: str, user: str) -> None:
        """Cancel a queued job with `cancel <request id>` and mark it cancelled.

        Raises PermissionError when user is neither the owner nor an operator and
        ValueError when the job is no longer queued.
        """
        job = self._queued_job(job_id, user)
        self.runner(["cancel", job.request_id], check=True)
        job.status = "cancelled"

    def move(self, job_id: str, user: str, printer: str) -> None:
        """Move a queued job to another configured printer with lpmove.

        Same permission and status rules as cancel(); an unknown printer raises KeyError
        and moving to the printer the job is already on raises ValueError.
        """
        if printer not in self.printers:
            raise KeyError(printer)
        job = self._queued_job(job_id, user)
        if job.printer == printer:
            raise ValueError("job is already on that printer")
        self.runner(["lpmove", job.request_id, printer], check=True)
        job.printer = printer

    def mark_printed(self, job_id: str) -> None:
        """Record that the printer finished a job (called by the status poller)."""
        self.get(job_id).status = "printed"

    def jobs_for(self, user: str) -> list[PrintJob]:
        """Return the jobs submitted by user, oldest first."""
        mine = [job for job in self.jobs.values() if job.owner == user]
        return sorted(mine, key=lambda job: job.submitted_at)

    def pages_waiting(self, printer: str) -> int:
        """Return the number of copies still queued on a printer."""
        return sum(j.copies for j in self.jobs.values() if j.printer == printer and j.status == "queued")


def _request_id(output: str) -> str:
    match = REQUEST_ID.search(output or "")
    if match is None:
        raise RuntimeError(f"unexpected lp output {output!r}")
    return match.group(1)
