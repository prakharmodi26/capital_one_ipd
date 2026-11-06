from django.urls import path

from modules.analysis import views
from modules.analysis.temporary_test_views import TemporaryTestChatView, TemporaryTestView

urlpatterns = [
    path("guidelines/tests", TemporaryTestView.as_view()),
    path("guidelines/tests/messages", TemporaryTestChatView.as_view()),
    path("analysis-runs/<uuid:run_id>", views.AnalysisRunDetailView.as_view()),
    path("analysis-runs/<uuid:run_id>/status", views.AnalysisRunStatusView.as_view()),
    path("analysis-runs/<uuid:run_id>/attempts", views.AnalysisRunAttemptsView.as_view()),
    path("analysis-runs/<uuid:run_id>/retry", views.AnalysisRunRetryView.as_view()),
]
