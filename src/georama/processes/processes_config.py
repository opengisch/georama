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
    def landing_description(self) -> str:
        """The description of the landing page."""
        return settings.PROCESSES_LANDING_DESCRIPTION
