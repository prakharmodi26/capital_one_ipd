from django.contrib.auth import authenticate, logout
from django.db import IntegrityError
from django.middleware.csrf import get_token
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound, Throttled, ValidationError
from rest_framework.generics import ListAPIView
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from modules.accounts import services
from modules.accounts.models import AccessRequest, User
from modules.accounts.serializers import (
    AccessRequestCreateSerializer,
    AccessRequestSerializer,
    LoginSerializer,
    MeSerializer,
    MeUpdateSerializer,
    PasswordChangeSerializer,
    PasswordResetSerializer,
    SessionSerializer,
    UserCreateSerializer,
    UserSerializer,
    UserUpdateSerializer,
)
from modules.audit.services import record_event
from shared.api.auth import CsrfOnlyAuthentication, IsAdminRole, IsAdminRoleForUnsafeMethods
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
        try:
            throttle.check()  # 429 before any password work once over the limit
        except Throttled:
            record_event(
                action="auth.sign_in",
                target_type="user",
                after={"category": "rate_limited"},
            )
            raise
        # Unknown, wrong-password and deactivated accounts all fail the same way.
        user = authenticate(
            request._request, username=email, password=data.validated_data["password"]
        )
        if user is None:
            try:
                throttle.check_ip()  # a busy shared address never blocks a correct password
            except Throttled:
                throttle.record_failure()
                record_event(
                    action="auth.sign_in",
                    target_type="user",
                    after={"category": "rate_limited"},
                )
                raise
            throttle.record_failure()
            record_event(
                action="auth.sign_in",
                target_type="user",
                after={"category": "invalid_credentials"},
            )
            raise InvalidCredentials()
        throttle.clear()
        services.sign_in(request._request, user)
        record_event(
            actor=user,
            action="auth.sign_in",
            target_type="user",
            target_id=user.pk,
            after={"category": "success"},
        )
        return Response(SessionSerializer({"user": user}).data)


class LogoutView(APIView):
    @extend_schema(request=None, responses={204: None})
    def post(self, request):
        actor = request.user
        record_event(
            actor=actor,
            action="auth.sign_out",
            target_type="user",
            target_id=actor.pk,
            after={"category": "success"},
        )
        logout(request._request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class SessionView(APIView):
    def dispatch(self, request, *args, **kwargs):
        get_token(request)  # make sure the browser receives a CSRF cookie, even when 401
        return super().dispatch(request, *args, **kwargs)

    @extend_schema(responses=SessionSerializer)
    def get(self, request):
        return Response(SessionSerializer({"user": request.user}).data)


class MeView(APIView):
    """Read or edit your own profile. Any signed-in user; nobody else's."""

    @extend_schema(responses=MeSerializer)
    def get(self, request):
        return Response(MeSerializer(request.user).data)

    @extend_schema(request=MeUpdateSerializer, responses=MeSerializer)
    def patch(self, request):
        data = MeUpdateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        user = services.update_profile(request.user, **data.validated_data)
        return Response(MeSerializer(user).data)


class MePasswordView(APIView):
    """Change your own password. Any signed-in user."""

    @extend_schema(request=PasswordChangeSerializer, responses={204: None})
    def post(self, request):
        data = PasswordChangeSerializer(data=request.data, context={"user": request.user})
        data.is_valid(raise_exception=True)
        services.change_password(request._request, new_password=data.validated_data["new_password"])
        return Response(status=status.HTTP_204_NO_CONTENT)


class UserListCreateView(ListAPIView):
    serializer_class = UserSerializer
    permission_classes = [IsAdminRoleForUnsafeMethods]

    def get_queryset(self):
        return User.objects.order_by("created_at")

    @extend_schema(request=UserCreateSerializer, responses={201: UserSerializer})
    def post(self, request):
        data = UserCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            user = services.create_user(**data.validated_data, actor=request.user)
        except IntegrityError as exc:  # two admins creating the same user at once
            raise ValidationError(
                {"email": ["A user with this email or username exists."]}
            ) from exc
        return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)


class UserDetailView(APIView):
    permission_classes = [IsAdminRole]

    @extend_schema(request=UserUpdateSerializer, responses=UserSerializer)
    def patch(self, request, user_id):
        _get_user_or_404(user_id)
        data = UserUpdateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        user = services.update_user(user_id, actor=request.user, **data.validated_data)
        return Response(UserSerializer(user).data)


class UserPasswordResetView(APIView):
    permission_classes = [IsAdminRole]

    @extend_schema(request=PasswordResetSerializer, responses={204: None})
    def post(self, request, user_id):
        _get_user_or_404(user_id)
        data = PasswordResetSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        services.reset_password(
            user_id, password=data.validated_data["password"], actor=request.user
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class AccessRequestListCreateView(ListAPIView):
    serializer_class = AccessRequestSerializer

    def get_permissions(self):
        # Anyone can send a request. Only admins can see the list.
        return [AllowAny()] if self.request.method == "POST" else [IsAdminRole()]

    def get_queryset(self):
        wanted = self.request.query_params.get("status", AccessRequest.Status.PENDING)
        return AccessRequest.objects.filter(status=wanted).order_by("created_at")

    @extend_schema(
        request=AccessRequestCreateSerializer, responses={201: AccessRequestSerializer}, auth=[]
    )
    def post(self, request):
        data = AccessRequestCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            access = services.submit_access_request(**data.validated_data)
        except IntegrityError as exc:  # the same email sent twice at the same moment
            raise ValidationError(
                {"email": ["A request for this email is already waiting for an admin."]}
            ) from exc
        return Response(AccessRequestSerializer(access).data, status=status.HTTP_201_CREATED)


class AccessRequestApproveView(APIView):
    permission_classes = [IsAdminRole]

    @extend_schema(request=None, responses={201: UserSerializer})
    def post(self, request, request_id):
        _get_access_request_or_404(request_id)
        user = services.approve_access_request(request_id, admin=request.user)
        return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)


class AccessRequestRejectView(APIView):
    permission_classes = [IsAdminRole]

    @extend_schema(request=None, responses=AccessRequestSerializer)
    def post(self, request, request_id):
        _get_access_request_or_404(request_id)
        access = services.reject_access_request(request_id, admin=request.user)
        return Response(AccessRequestSerializer(access).data)


def _get_access_request_or_404(request_id):
    if not AccessRequest.objects.filter(pk=request_id).exists():
        raise NotFound()


def _get_user_or_404(user_id):
    user = User.objects.filter(pk=user_id).first()
    if user is None:
        raise NotFound()
    return user
