"""URL conf with throwaway views used only to exercise the shared API plumbing."""

from django.urls import path
from rest_framework import serializers
from rest_framework.exceptions import NotFound
from rest_framework.generics import ListAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from shared.api.pagination import StandardPagination


class ItemSerializer(serializers.Serializer):
    name = serializers.CharField()
    qty = serializers.IntegerField()


class DetailView(APIView):
    authentication_classes: list = []
    permission_classes: list = []

    def get(self, request):
        return Response({"id": "abc"})

    def post(self, request):
        ItemSerializer(data=request.data).is_valid(raise_exception=True)
        return Response(status=201)


class MissingView(APIView):
    authentication_classes: list = []
    permission_classes: list = []

    def get(self, request):
        raise NotFound()


class BoomView(APIView):
    authentication_classes: list = []
    permission_classes: list = []

    def get(self, request):
        raise RuntimeError("secret internals")


class ListView(ListAPIView):
    authentication_classes: list = []
    permission_classes: list = []
    pagination_class = StandardPagination
    serializer_class = ItemSerializer
    queryset = None

    def get_queryset(self):
        return [{"name": f"n{i}", "qty": i} for i in range(30)]


urlpatterns = [
    path("detail", DetailView.as_view()),
    path("missing", MissingView.as_view()),
    path("boom", BoomView.as_view()),
    path("items", ListView.as_view()),
]
