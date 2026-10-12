import contextvars
import uuid

# Holds the current request's ID so code that has no `request` object (a
# logging filter, a helper deep in a service) can still read it.
_current_request_id = contextvars.ContextVar("request_id", default=None)


def get_request_id():
    """The ID of the request being handled, or None outside a request."""
    return _current_request_id.get()


class RequestIdMiddleware:
    """Attach a request ID to every request and echo it in X-Request-ID.

    A client-supplied ID is kept only when it is a valid UUID, so arbitrary
    client text never reaches logs or error bodies.
    """

    header = "X-Request-ID"

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.request_id = self._resolve(request.headers.get(self.header))
        token = _current_request_id.set(request.request_id)
        try:
            response = self.get_response(request)
        finally:
            _current_request_id.reset(token)
        response[self.header] = request.request_id
        return response

    @staticmethod
    def _resolve(supplied):
        try:
            return str(uuid.UUID(supplied))
        except (TypeError, ValueError, AttributeError):
            return str(uuid.uuid4())
