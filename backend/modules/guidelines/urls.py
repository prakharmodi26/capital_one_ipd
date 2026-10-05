from django.urls import path

from modules.guidelines import views

urlpatterns = [
    path("guidelines/active", views.ActiveGuidelineView.as_view()),
    path("guidelines/versions", views.GuidelineVersionListCreateView.as_view()),
    path("guidelines/versions/<uuid:version_id>", views.GuidelineVersionDetailView.as_view()),
    path("guidelines/versions/<uuid:version_id>/activate", views.GuidelineActivateView.as_view()),
]
