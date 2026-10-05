from django.urls import path

from modules.analysis import views

urlpatterns = [
    path("analysis-runs/<uuid:run_id>", views.AnalysisRunDetailView.as_view()),
    path("analysis-runs/<uuid:run_id>/status", views.AnalysisRunStatusView.as_view()),
]
