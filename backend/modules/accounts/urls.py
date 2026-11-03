from django.urls import path

from modules.accounts import views

urlpatterns = [
    path("auth/login", views.LoginView.as_view()),
    path("auth/logout", views.LogoutView.as_view()),
    path("auth/session", views.SessionView.as_view()),
    path("me", views.MeView.as_view()),
    path("me/password", views.MePasswordView.as_view()),
    path("users", views.UserListCreateView.as_view()),
    path("users/<uuid:user_id>", views.UserDetailView.as_view()),
    path("users/<uuid:user_id>/password-reset", views.UserPasswordResetView.as_view()),
    path("access-requests", views.AccessRequestListCreateView.as_view()),
    path("access-requests/<uuid:request_id>/approve", views.AccessRequestApproveView.as_view()),
    path("access-requests/<uuid:request_id>/reject", views.AccessRequestRejectView.as_view()),
]
