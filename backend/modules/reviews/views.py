from rest_framework.generics import ListAPIView

from modules.submissions.serializers import SubmissionSerializer
from shared import stubs


class ReviewQueueView(ListAPIView):
    serializer_class = SubmissionSerializer

    def get_queryset(self):
        return [s for s in stubs.SUBMISSIONS if s["effective_verdict"] == "needs_review"]
