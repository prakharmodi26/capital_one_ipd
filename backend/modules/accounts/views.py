from django.db import IntegrityError
from django.middleware.csrf import get_token
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound, ValidationError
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
    PasswordResetSerializer,
    SessionSerializer,
    UserCreateSerializer,
    UserSerializer,
    UserUpdateSerializer,
)
from shared import stubs
from shared.api.exceptions import InvalidCredentials
from shared.api.stub_auth import SESSION_KEY, IsAdminRole, find_account


class LoginView(APIView):
    authentication_classes: list = []
    permission_classes = [AllowAny]

    def get_authenticate_header(self, request):
        return "Session"  # keep 401 (not 403) for bad credentials

    @extend_schema(request=LoginSerializer, responses=SessionSerializer, auth=[])
    def post(self, request):
        data = LoginSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        account = find_account(data.validated_data["email"].lower())
        if (
            account is None
            or account["status"] != "active"
            or data.validated_data["password"] != stubs.DEMO_PASSWORD
        ):
            raise InvalidCredentials()
        request._request.session.cycle_key()
        request._request.session[SESSION_KEY] = account["email"]
        return Response(SessionSerializer({"user": account}).data)


class LogoutView(APIView):
    @extend_schema(request=None, responses={204: None})
    def post(self, request):
        request._request.session.flush()
        return Response(status=status.HTTP_204_NO_CONTENT)


class SessionView(APIView):
    def dispatch(self, request, *args, **kwargs):
        get_token(request)  # make sure the browser receives a CSRF cookie, even when 401
        return super().dispatch(request, *args, **kwargs)

    @extend_schema(responses=SessionSerializer)
    def get(self, request):
        return Response(SessionSerializer({"user": find_account(request.user.email)}).data)


class UserListCreateView(ListAPIView):
    serializer_class = UserSerializer

    def get_queryset(self):
        return User.objects.order_by("created_at")

    def get_permissions(self):
        return [IsAdminRole()] if self.request.method == "POST" else super().get_permissions()

    @extend_schema(request=UserCreateSerializer, responses={201: UserSerializer})
    def post(self, request):
        data = UserCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            user = services.create_user(**data.validated_data)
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
        user = services.update_user(user_id, **data.validated_data)
        return Response(UserSerializer(user).data)


class UserPasswordResetView(APIView):
    permission_classes = [IsAdminRole]

    @extend_schema(request=PasswordResetSerializer, responses={204: None})
    def post(self, request, user_id):
        _get_user_or_404(user_id)
        data = PasswordResetSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        services.reset_password(user_id, password=data.validated_data["password"])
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
        user = services.approve_access_request(request_id, admin=_acting_admin(request))
        return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)


class AccessRequestRejectView(APIView):
    permission_classes = [IsAdminRole]

    @extend_schema(request=None, responses=AccessRequestSerializer)
    def post(self, request, request_id):
        _get_access_request_or_404(request_id)
        access = services.reject_access_request(request_id, admin=_acting_admin(request))
        return Response(AccessRequestSerializer(access).data)


def _get_access_request_or_404(request_id):
    if not AccessRequest.objects.filter(pk=request_id).exists():
        raise NotFound()


def _acting_admin(request):
    # With the fake login, the signed-in admin isn't a real row in the users table,
    # so this can be None. Once real login (3.2) lands, it is always the real admin.
    return User.objects.filter(email=request.user.email).first()


def _get_user_or_404(user_id):
    user = User.objects.filter(pk=user_id).first()
    if user is None:
        raise NotFound()
    return user
