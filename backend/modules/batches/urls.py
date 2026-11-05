from django.urls import path

from modules.batches import views

urlpatterns = [
    path("batches", views.BatchListCreateView.as_view()),
    path("batches/<uuid:batch_id>", views.BatchDetailView.as_view()),
    path("batches/<uuid:batch_id>/photos", views.BatchPhotosView.as_view()),
    path("batches/<uuid:batch_id>/uploads", views.BatchUploadView.as_view()),
    path("batches/<uuid:batch_id>/start", views.BatchStartView.as_view()),
    path("batches/<uuid:batch_id>/cancel", views.BatchCancelView.as_view()),
    path("batches/<uuid:batch_id>/retry-failures", views.BatchRetryFailuresView.as_view()),
]
