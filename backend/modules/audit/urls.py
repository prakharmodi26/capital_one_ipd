from django.urls import path

from modules.audit.views import AuditEventListView

urlpatterns = [
    path("audit-events", AuditEventListView.as_view()),
]
