from collections.abc import Iterable

from flytower.interface.dispatcher.common import JobState
from flytower.interface.job.common.input import ExecutionMode
from flytower.interface.job.process.description import (
    ProcessDescription,
    ProcessDescriptions,
    ProcessWarning,
)
from flytower.interface.job.process.input import JobParameterExecuteProcess

from georama.processes.apps import flytower_redis_state_queue
from georama.processes.processes_config import Config


async def process_descriptions() -> ProcessDescriptions:
    """The descriptions of the processes the alive process-workers serve and Georama may
    publish. Empty as long as no process-worker is alive.

    Returns:
        The publishable process descriptions and their warnings.
    """
    # processes for internal use are never handed to the publishing side of georama, they
    # are called by georama itself through `submit_job`
    return publishable_process_descriptions(await flytower_redis_state_queue.process_descriptions())


def publishable_process_descriptions(
    process_descriptions: ProcessDescriptions,
) -> ProcessDescriptions:
    """Leaves out the processes Flytower marks as `internal` together with their warnings. They
    are there for Georama itself, a publisher never gets to see them.

    Args:
        process_descriptions: The descriptions as Flytower serves them.

    Returns:
        The descriptions without the internal processes.
    """
    internal_algorithm_ids = {
        process_description.id
        for process_description in process_descriptions.processes
        if process_description.internal
    }
    return ProcessDescriptions(
        processes=[
            process_description
            for process_description in process_descriptions.processes
            if process_description.id not in internal_algorithm_ids
        ],
        warnings=[
            process_warning
            for process_warning in process_descriptions.warnings
            if process_warning.process_id not in internal_algorithm_ids
        ],
    )


async def process_descriptions_by_algorithm_id(
    algorithm_ids: Iterable[str],
) -> dict[str, ProcessDescription]:
    """Looks up the descriptions of several published processes with one read from redis.

    Args:
        algorithm_ids: The QGIS processing algorithm ids of the processes.

    Returns:
        The descriptions by algorithm id, an algorithm no worker serves is missing.
    """
    algorithm_ids = set(algorithm_ids)
    return {
        process_description.id: process_description
        for process_description in (await process_descriptions()).processes
        if process_description.id in algorithm_ids
    }


async def process_description(algorithm_id: str) -> ProcessDescription | None:
    return (await process_descriptions_by_algorithm_id([algorithm_id])).get(algorithm_id)


async def process_warnings_by_algorithm_id(
    algorithm_ids: Iterable[str],
) -> dict[str, ProcessWarning]:
    """Looks up the warnings of several published processes with one read from redis. A
    warning tells the publisher that the workers don't agree on a process.

    Args:
        algorithm_ids: The QGIS processing algorithm ids of the processes.

    Returns:
        The warnings by algorithm id, a process without warning is missing.
    """
    algorithm_ids = set(algorithm_ids)
    return {
        process_warning.process_id: process_warning
        for process_warning in (await process_descriptions()).warnings
        if process_warning.process_id in algorithm_ids
    }


async def process_warning(algorithm_id: str) -> ProcessWarning | None:
    return (await process_warnings_by_algorithm_id([algorithm_id])).get(algorithm_id)


async def served_algorithm_ids() -> set[str]:
    """The algorithm ids an alive process-worker serves. A published process whose
    algorithm is not among them can't be executed right now.

    Returns:
        The algorithm ids of the publishable processes.
    """
    return {
        process_description.id for process_description in (await process_descriptions()).processes
    }


def non_published_process_descriptions(
    process_descriptions: ProcessDescriptions,
    published_algorithm_ids: set[str],
    search: str,
) -> list[ProcessDescription]:
    """The processes a publisher could still publish, for the list to pick from.

    Args:
        process_descriptions: The publishable descriptions.
        published_algorithm_ids: The algorithm ids which are published already.
        search: Text the algorithm id has to contain, case insensitive, empty for all.

    Returns:
        The descriptions which are not published yet.
    """
    return [
        process_description
        for process_description in process_descriptions.processes
        if process_description.id not in published_algorithm_ids
        and search.lower() in process_description.id.lower()
    ]


async def submit_job(
    job_id: str,
    job_parameter: JobParameterExecuteProcess,
    execution_mode: ExecutionMode = ExecutionMode.ASYNC,
) -> None:
    """Hands the job to the process-workers and returns right away.

    Args:
        job_id: The id of the Georama job, Flytower keeps the state under the same id.
        job_parameter: The execute request on the wire.
        execution_mode: `ExecutionMode.SYNC` if `wait_for_job` follows, only then the
            worker notifies when it is done.
    """
    await flytower_redis_state_queue.submit(job_id, job_parameter, execution_mode)


async def dismiss_job(job_id: str) -> None:
    """Asks the process-workers to stop the job. A queued job never starts, a running one
    is canceled by its worker a moment later.

    Args:
        job_id: The id of the job.
    """
    await flytower_redis_state_queue.dismiss(job_id)


async def job_state(job_id: str) -> JobState | None:
    return await flytower_redis_state_queue.state(job_id)


async def wait_for_job(job_id: str) -> JobState | None:
    """Waits for a synchronously executed job, at most the configured
    `PROCESSES_SYNC_EXECUTE_TIMEOUT`. A job which isn't finished by then is answered like
    an asynchronous one.

    Args:
        job_id: The id of the job.

    Returns:
        The state after the job finished or the timeout passed, `None` if Flytower doesn't know
        the job (anymore).
    """
    return await flytower_redis_state_queue.wait(job_id, to=Config().sync_execute_timeout)
