"""This module contains the documents of OGC API - Processes - Part 1: Core 1.0 as Georama
answers them. Each type is shaped along its schema
(https://schemas.opengis.net/ogcapi/processes/part1/1.0/openapi/schemas/), named in the
docstring, and holds only what Georama uses. The serializers next to it render them, an
optional value which is `None` is left out there.

They are Georama's own and not the ones of Flytower on the wire, the mappers translate between
both. So the API can evolve without touching the contract with the process-workers.
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum


@dataclass
class Link:
    """A link of a document (`link.yaml`).

    Attributes:
        href: The absolute URL.
        type: The media type of the linked document.
        rel: The relation, e.g. `self`, `alternate` or `service-desc`.
        title: Human readable text of the link.
        href_lang: The language of the linked document, rendered as `hreflang`.
    """

    href: str = field()
    type: str | None = field(default=None)
    rel: str | None = field(default=None)
    title: str | None = field(default=None)
    href_lang: str | None = field(default=None)


@dataclass
class Base:
    """The common part of every document which links to others."""

    links: list[Link] = field()


class JobControlOptions(StrEnum):
    """How a process can be executed (`jobControlOptions.yaml`). Georama offers sync and
    async, dismiss is not implemented yet.
    """

    SYNC = "sync-execute"
    ASYNC = "async-execute"
    DISMISS = "dismiss"


class TransmissionMode(StrEnum):
    """How an output is returned (`transmissionMode.yaml`)."""

    VALUE = "value"
    REFERENCE = "reference"


@dataclass(kw_only=True)
class Schema:
    """The subset of the OpenAPI 3.0 schema object (`schema.yaml`) which describes the
    values of inputs and outputs. It has no `const`, a choice is an entry of `one_of` with
    its value as `enum` of one and a `title`.

    Attributes:
        type: The JSON Schema type (`string`, `number`, `integer`, `boolean`).
        format: The format of the value.
        title: Human readable name, used on the entries of `one_of`.
        description: Human readable details, e.g. kind and project of a layer.
        minimum: The inclusive minimum of a numeric value.
        maximum: The inclusive maximum of a numeric value.
        enum: The valid values.
        default: The value used when none is passed.
        one_of: The choices of an input, or the formats a file output is offered in.
        content_media_type: The media type of a value which is a file.
    """

    type: str | None = field(default=None)
    format: str | None = field(default=None)
    title: str | None = field(default=None)
    description: str | None = field(default=None)
    minimum: int | float | None = field(default=None)
    maximum: int | float | None = field(default=None)
    enum: list[bool | int | float | str] | None = field(default=None)
    default: bool | int | float | str | None = field(default=None)
    one_of: list["Schema"] | None = field(default=None)
    content_media_type: str | None = field(default=None)


@dataclass(kw_only=True)
class InputDescription:
    """The description of an input of a process (`inputDescription.yaml`).

    Attributes:
        title: Human readable name of the input.
        description: Human readable details.
        schema: The schema of a single value.
        min_occurs: How many values are needed at least, 0 for an optional input.
        max_occurs: How many values are allowed at most, `unbounded` for no limit.
    """

    title: str = field()
    description: str | None = field(default=None)
    schema: Schema = field()
    min_occurs: int = field(default=1)
    max_occurs: int | str = field(default=1)

    @property
    def required(self) -> bool:
        # an input with a default can be left out, QGIS takes the default then
        return self.min_occurs > 0 and self.schema.default is None

    @property
    def multiple(self) -> bool:
        return self.max_occurs != 1


@dataclass(kw_only=True)
class OutputDescription:
    """The description of an output of a process (`outputDescription.yaml`).

    Attributes:
        title: Human readable name of the output.
        schema: The schema of the value, for a file the formats as `one_of`.
    """

    title: str = field()
    schema: Schema = field()

    @property
    def media_types(self) -> list[str]:
        """The formats a file output is offered in, the first is the default. Empty for
        an output which is no file.
        """
        if self.schema.one_of is None:
            return []
        return [schema.content_media_type for schema in self.schema.one_of]


@dataclass
class ProcessBase(Base):
    """A process as the process list shows it (`processSummary.yaml`).

    Attributes:
        description: Human readable details.
        id: The identifier of the process, the id of the QGIS processing algorithm.
        job_control_options: How the process can be executed.
        output_transmission: How the outputs are returned.
        title: Human readable name.
        version: The version of the process.
    """

    description: str | None = field()
    id: str = field()
    job_control_options: list[JobControlOptions] = field()
    output_transmission: list[TransmissionMode] = field()
    title: str = field()
    version: str = field()


@dataclass
class ProcessDetail(ProcessBase):
    """The full description of a process (`process.yaml`).

    Attributes:
        inputs: The inputs by id.
        outputs: The outputs by id.
    """

    inputs: dict[str, InputDescription] = field()
    outputs: dict[str, OutputDescription] = field()


@dataclass
class Processes(Base):
    """The process list (`processList.yaml`)."""

    processes: list[ProcessBase] = field()


@dataclass
class Format:
    """The format an output is asked for in (`format.yaml`)."""

    media_type: str = field()


@dataclass
class ExecuteOutput:
    """An output as the execute request asks for it (`output.yaml`)."""

    format: Format = field()


@dataclass
class Execute:
    """The execute request of a client (`execute.yaml`).

    Attributes:
        inputs: The values by input id, a list for an input which takes several values.
        outputs: The format per output id, an output which is left out comes in its
            first format.
    """

    inputs: dict[str, list | bool | int | float | str] = field(default_factory=dict)
    outputs: dict[str, ExecuteOutput] = field(default_factory=dict)


@dataclass
class Results:
    """The results of a job (`results.yaml`).

    Attributes:
        outputs: The value by output id, a literal or the link to the file.
    """

    outputs: dict[str, Link | bool | int | float | str] = field()


@dataclass
class Landing(Base):
    """The landing page (`landingPage.yaml`)."""

    title: str = field()
    description: str = field()


@dataclass
class Conformance:
    """The conformance classes the API implements (`confClasses.yaml`)."""

    conforms_to: list[str] = field()


class StatusCode(StrEnum):
    """The status of a job (`statusCode.yaml`)."""

    ACCEPTED = "accepted"
    RUNNING = "running"
    SUCCESSFUL = "successful"
    FAILED = "failed"
    DISMISSED = "dismissed"


@dataclass
class StatusInfo(Base):
    """The status of a job (`statusInfo.yaml`).

    Attributes:
        type: Always `process`.
        job_id: The identifier of the job.
        process_id: The identifier of the process it executes.
        status: The status of the job.
        message: What the process-worker tells about the job, e.g. the error.
        progress: The progress in percent, only if the algorithm reports it.
        created: When the job was created.
        started: When the job was started.
        finished: When the job finished.
        updated: When the status was updated the last time.
    """

    type: str = field()
    job_id: str = field()
    process_id: str = field()
    status: StatusCode = field()
    message: str | None = field(default=None)
    progress: int | None = field(default=None)
    created: datetime | None = field(default=None)
    started: datetime | None = field(default=None)
    finished: datetime | None = field(default=None)
    updated: datetime | None = field(default=None)


@dataclass
class Jobs(Base):
    """The job list (`jobList.yaml`)."""

    jobs: list[StatusInfo] = field()


class ExceptionType(StrEnum):
    """The type of an exception document, the exceptions Part 1 defines."""

    # RFC 9457, the problem is told by the HTTP status alone, Part 1 has no own type for it
    ABOUT_BLANK = "about:blank"
    NO_SUCH_PROCESS = "http://www.opengis.net/def/exceptions/ogcapi-processes-1/1.0/no-such-process"
    NO_SUCH_JOB = "http://www.opengis.net/def/exceptions/ogcapi-processes-1/1.0/no-such-job"
    RESULT_NOT_READY = (
        "http://www.opengis.net/def/exceptions/ogcapi-processes-1/1.0/result-not-ready"
    )
    JOB_RESULTS_FAILED = (
        "http://www.opengis.net/def/exceptions/ogcapi-processes-1/1.0/job-results-failed"
    )


@dataclass
class ExceptionDocument:
    """The answer of an error (`exception.yaml`), the problem details of RFC 9457.

    Attributes:
        type: What kind of error it is.
        title: Human readable summary.
        status: The HTTP status code.
        detail: Human readable details of this occurrence.
        instance: The URL of this occurrence.
        errors: The validation errors of an invalid execute request.
    """

    type: ExceptionType = field()
    title: str | None = field(default=None)
    status: int | None = field(default=None)
    detail: str | None = field(default=None)
    instance: str | None = field(default=None)
    errors: dict | None = field(default=None)
