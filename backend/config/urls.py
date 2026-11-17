from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from modules.core.views import health, ready

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/health", health),
    path("api/v1/ready", ready),
    path("api/v1/", include("modules.accounts.urls")),
    path("api/v1/", include("modules.guidelines.urls")),
    path("api/v1/", include("modules.submissions.urls")),
    path("api/v1/", include("modules.analysis.urls")),
    path("api/v1/", include("modules.reviews.urls")),
    path("api/v1/", include("modules.audit.urls")),
    path("api/schema", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs", SpectacularSwaggerView.as_view(url_name="schema")),
]
