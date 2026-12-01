from rest_framework.exceptions import APIException

from georama.processes.interface.ogc_api.processes.part1.v_100.main import ExceptionDocument


class OgcApiException(APIException):
    """An error the OGC API answers with its exception document. It is raised where the
    error shows up, e.g. deep in `aget_object`, and `OgcApiExceptionMixin` turns it into
    the response.
    """

    def __init__(self, exception_document: ExceptionDocument, wait: float | None = None):
        self.status_code = exception_document.status
        self.exception_document = exception_document
        # seconds until a retry makes sense, the REST framework answers it as `Retry-After`
        self.wait = wait
        super().__init__(exception_document.title)
