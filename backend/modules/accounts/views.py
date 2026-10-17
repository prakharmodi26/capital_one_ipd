import uuid
from datetime import UTC, datetime

from django.contrib.auth import authenticate, login, logout
from django.middleware.csrf import get_token
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.generics import ListAPIView
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from modules.accounts.serializers import (
    LoginSerializer,
    SessionSerializer,
    UserCreateSerializer,
    UserSerializer,
    UserUpdateSerializer,
)
from shared import stubs
from shared.api.auth import CsrfOnlyAuthentication, IsAdminRole
from shared.api.exceptions import InvalidCredentials
from shared.api.login_throttle import LoginThrottle


class LoginView(APIView):
    authentication_classes: list = [CsrfOnlyAuthentication]
    permission_classes = [AllowAny]

    def get_authenticate_header(self, request):
        return "Session"  # keep 401 (not 403) for bad credentials

    @extend_schema(request=LoginSerializer, responses=SessionSerializer, auth=[])
    def post(self, request):
        data = LoginSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        email = data.validated_data["email"].lower()
        throttle = LoginThrottle(request._request, email)
        throttle.check()  # 429 before any password work once over the limit
        # Unknown, wrong-password and deactivated accounts all fail the same way.
        user = authenticate(
            request._request, username=email, password=data.validated_data["password"]
        )
        if user is None:
            throttle.record_failure()
            raise InvalidCredentials()
        throttle.clear()
        login(request._request, user)  # rotates the session key
        return Response(SessionSerializer({"user": user}).data)


class LogoutView(APIView):
    @extend_schema(request=None, responses={204: None})
    def post(self, request):
        logout(request._request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class SessionView(APIView):
    def dispatch(self, request, *args, **kwargs):
        get_token(request)  # make sure the browser receives a CSRF cookie, even when 401
        return super().dispatch(request, *args, **kwargs)

    @extend_schema(responses=SessionSerializer)
    def get(self, request):
        return Response(SessionSerializer({"user": request.user}).data)


class UserListCreateView(ListAPIView):
    serializer_class = UserSerializer

    def get_queryset(self):
        return stubs.USERS

    def get_permissions(self):
        return [IsAdminRole()] if self.request.method == "POST" else super().get_permissions()

    @extend_schema(request=UserCreateSerializer, responses={201: UserSerializer})
    def post(self, request):
        data = UserCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        new = {
            "id": uuid.uuid4(),
            "email": data.validated_data["email"].lower(),
            "username": data.validated_data["username"],
            "role": data.validated_data["role"],
            "status": "active",
            "created_at": datetime.now(UTC),
            "deactivated_at": None,
        }
        return Response(UserSerializer(new).data, status=status.HTTP_201_CREATED)


class UserDetailView(APIView):
    permission_classes = [IsAdminRole]

    @extend_schema(request=UserUpdateSerializer, responses=UserSerializer)
    def patch(self, request, user_id):
        account = next((u for u in stubs.USERS if u["id"] == user_id), None)
        if account is None:
            raise NotFound()
        data = UserUpdateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        updated = {**account, **data.validated_data}
        if updated["status"] == "deactivated":
            updated["deactivated_at"] = datetime.now(UTC)
        return Response(UserSerializer(updated).data)


class UserPasswordResetView(APIView):
    permission_classes = [IsAdminRole]

    @extend_schema(request=None, responses={204: None})
    def post(self, request, user_id):
        if not any(u["id"] == user_id for u in stubs.USERS):
            raise NotFound()
        return Response(status=status.HTTP_204_NO_CONTENT)
