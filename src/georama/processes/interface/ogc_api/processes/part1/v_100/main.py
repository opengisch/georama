from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum


@dataclass
class Link:
    href: str = field()
    type: str | None = field(default=None)
    rel: str | None = field(default=None)
    title: str | None = field(default=None)
    href_lang: str | None = field(default=None)


@dataclass
class Base:
    links: list[Link] = field()


class JobControlOptions(StrEnum):
    SYNC = "sync-execute"
    ASYNC = "async-execute"
    DISMISS = "dismiss"


class TransmissionMode(StrEnum):
    VALUE = "value"
    REFERENCE = "reference"


@dataclass(kw_only=True)
class Schema:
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
    title: str = field()
    description: str | None = field(default=None)
    schema: Schema = field()
    min_occurs: int = field(default=1)
    max_occurs: int | str = field(default=1)

    @property
    def required(self) -> bool:
        return self.min_occurs > 0 and self.schema.default is None

    @property
    def multiple(self) -> bool:
        return self.max_occurs != 1


@dataclass(kw_only=True)
class OutputDescription:
    title: str = field()
    schema: Schema = field()

    @property
    def media_types(self) -> list[str]:
        if self.schema.one_of is None:
            return []
        return [schema.content_media_type for schema in self.schema.one_of]


@dataclass
class ProcessBase(Base):
    description: str | None = field()
    id: str = field()
    job_control_options: list[JobControlOptions] = field()
    output_transmission: list[TransmissionMode] = field()
    title: str = field()
    version: str = field()


@dataclass
class ProcessDetail(ProcessBase):
    inputs: dict[str, InputDescription] = field()
    outputs: dict[str, OutputDescription] = field()


@dataclass
class Processes(Base):
    processes: list[ProcessBase] = field()


@dataclass
class Format:
    media_type: str = field()


@dataclass
class ExecuteOutput:
    format: Format = field()


@dataclass
class Execute:
    inputs: dict[str, list | bool | int | float | str] = field(default_factory=dict)
    outputs: dict[str, ExecuteOutput] = field(default_factory=dict)


@dataclass
class Results:
    outputs: dict[str, Link | bool | int | float | str] = field()


@dataclass
class Landing(Base):
    title: str = field()
    description: str = field()


@dataclass
class Conformance:
    conforms_to: list[str] = field()


class StatusCode(StrEnum):
    ACCEPTED = "accepted"
    RUNNING = "running"
    SUCCESSFUL = "successful"
    FAILED = "failed"
    DISMISSED = "dismissed"


@dataclass
class StatusInfo(Base):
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
    jobs: list[StatusInfo] = field()


class ExceptionType(StrEnum):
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
    type: ExceptionType = field()
    title: str | None = field(default=None)
    status: int | None = field(default=None)
    detail: str | None = field(default=None)
    instance: str | None = field(default=None)
    errors: dict | None = field(default=None)
