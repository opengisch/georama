from datetime import timedelta
from pathlib import Path

from django.conf import settings


class Config:
    """The settings of the processes app, read when they are asked for."""

    @property
    def sync_execute_timeout(self) -> float:
        """Timeout in seconds."""
        return settings.PROCESSES_SYNC_EXECUTE_TIMEOUT

    @property
    def job_expire(self) -> timedelta:
        """How long a job and its outputs are kept after it was created."""
        return timedelta(seconds=settings.PROCESSES_JOB_EXPIRE)

    @property
    def job_poll_interval(self) -> int:
        """Interval in seconds."""
        return settings.PROCESSES_JOB_POLL_INTERVAL

    @property
    def output_dir(self) -> Path:
        """Where the process-workers write the outputs, shared with Georama."""
        return Path(settings.PROCESSES_OUTPUT_DIR)

    @property
    def anonymous_execute_rate(self) -> str | None:
        """Executions of all anonymous clients together per time window, `None` is no
        limit.
        """
        return settings.PROCESSES_ANONYMOUS_EXECUTE_RATE or None

    @property
    def user_execute_rate(self) -> str | None:
        """Executions of a user per time window, `None` is no limit."""
        return settings.PROCESSES_USER_EXECUTE_RATE or None

    @property
    def max_unfinished_jobs(self) -> int:
        """Jobs an issuer may have queued or running at the same time."""
        return settings.PROCESSES_MAX_UNFINISHED_JOBS

    @property
    def output_min_free_space(self) -> int:
        """Bytes which have to be free in the output dir to accept an execution."""
        return settings.PROCESSES_OUTPUT_MIN_FREE_SPACE * 1024 * 1024

    @property
    def landing_description(self) -> str:
        """The description of the landing page."""
        return settings.PROCESSES_LANDING_DESCRIPTION
