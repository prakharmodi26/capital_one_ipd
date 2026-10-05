"""drf-spectacular hook: document the {"data": ...} envelope the renderer adds."""


def wrap_data_envelope(result, generator, request, public):
    for path_item in result.get("paths", {}).values():
        for operation in path_item.values():
            if not isinstance(operation, dict):
                continue
            for code, response in operation.get("responses", {}).items():
                if not str(code).startswith("2"):
                    continue
                media = response.get("content", {}).get("application/json")
                if not media or "schema" not in media:
                    continue
                inner = media["schema"]
                if "pagination" in inner.get("properties", {}):
                    continue  # paginated lists already carry the envelope
                media["schema"] = {
                    "type": "object",
                    "required": ["data"],
                    "properties": {"data": inner},
                }
    return result
