from django.urls import path

from modules.reviews import views

urlpatterns = [path("review-queue", views.ReviewQueueView.as_view())]
