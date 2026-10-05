import uuid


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
        response = self.get_response(request)
        response[self.header] = request.request_id
        return response

    @staticmethod
    def _resolve(supplied):
        try:
            return str(uuid.UUID(supplied))
        except (TypeError, ValueError, AttributeError):
            return str(uuid.uuid4())
