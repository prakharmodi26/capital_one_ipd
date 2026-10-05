from rest_framework.renderers import JSONRenderer


class Enveloped(dict):
    """A payload that already carries its own envelope (e.g. paginated lists)."""


class EnvelopeRenderer(JSONRenderer):
    """Wrap successful bodies as {"data": ...}; error bodies pass through."""

    def render(self, data, accepted_media_type=None, renderer_context=None):
        response = (renderer_context or {}).get("response")
        if response is not None and response.status_code < 400 and data is not None:
            if not isinstance(data, Enveloped):
                data = {"data": data}
        return super().render(data, accepted_media_type, renderer_context)
