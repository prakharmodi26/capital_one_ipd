from django.urls import path

from modules.submissions import views

urlpatterns = [
    path("submissions", views.SubmissionListCreateView.as_view()),
    path("submissions/<uuid:submission_id>", views.SubmissionDetailView.as_view()),
    path("submissions/<uuid:submission_id>/runs", views.SubmissionRunsView.as_view()),
    path("submissions/<uuid:submission_id>/download", views.SubmissionDownloadView.as_view()),
    path("submissions/<uuid:submission_id>/thumbnail", views.SubmissionThumbnailView.as_view()),
    path("history", views.HistoryView.as_view()),
]
