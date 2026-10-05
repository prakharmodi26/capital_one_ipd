from rest_framework.pagination import PageNumberPagination

from shared.api.renderers import Enveloped


class StandardPagination(PageNumberPagination):
    page_size = 25
    page_size_query_param = "page_size"
    max_page_size = 100

    def get_paginated_response(self, data):
        from rest_framework.response import Response

        paginator = self.page.paginator
        return Response(
            Enveloped(
                data=data,
                pagination={
                    "page": self.page.number,
                    "page_size": self.get_page_size(self.request),
                    "total_items": paginator.count,
                    "total_pages": paginator.num_pages,
                },
            )
        )

    def get_paginated_response_schema(self, schema):
        return {
            "type": "object",
            "required": ["data", "pagination"],
            "properties": {
                "data": schema,
                "pagination": {
                    "type": "object",
                    "properties": {
                        "page": {"type": "integer"},
                        "page_size": {"type": "integer"},
                        "total_items": {"type": "integer"},
                        "total_pages": {"type": "integer"},
                    },
                },
            },
        }
