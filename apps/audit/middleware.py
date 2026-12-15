import uuid
from contextvars import ContextVar

_current_request = ContextVar("uos_request", default=None)
_correlation = ContextVar("uos_correlation", default="")


def current_request():
    return _current_request.get()


def current_correlation_id():
    return _correlation.get()


class AuditContextMiddleware:
    """Stores request/correlation id so audit.log() can attribute events without passing request around."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        cid = str(uuid.uuid4())
        t1 = _current_request.set(request)
        t2 = _correlation.set(cid)
        request.correlation_id = cid
        try:
            response = self.get_response(request)
        finally:
            _current_request.reset(t1)
            _correlation.reset(t2)
        response["X-Correlation-ID"] = cid
        return response
