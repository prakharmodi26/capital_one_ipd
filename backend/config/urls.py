from django.contrib import admin
from django.urls import path

from modules.core.views import health

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/health", health),
]
