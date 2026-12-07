from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.cv.manual_generation import ManualGenerationRejected, start_background_cv_generation
from apps.jobs.models import Job

from . import services
from .models import ApplicationAnswers, JobApplication
from .serializers import ApplicationAnswersSerializer, JobApplicationSerializer, OutcomeSerializer

# Sprint 90 (SPEC-DELTA A29–A33): API delle candidature, solo Executive (403
# `executive_required` per gli altri piani). Permessi di default (login e
# accettazione dei testi legali).


def _forbidden(exc):
    return Response({"detail": str(exc), "code": "executive_required"}, status=status.HTTP_403_FORBIDDEN)


def _payload(request, application):
    answers = services.answers_for(request.user)
    return JobApplicationSerializer(application, context={"request": request, "answers": answers}).data


class ApplicationAnswersView(APIView):
    def get(self, request):
        try:
            services.ensure_available(request.user)
        except services.ApplicationsNotAvailable as exc:
            return _forbidden(exc)
        answers = ApplicationAnswers.objects.filter(user=request.user).first() or ApplicationAnswers(user=request.user)
        return Response(ApplicationAnswersSerializer(answers).data)

    def put(self, request):
        try:
            services.ensure_available(request.user)
        except services.ApplicationsNotAvailable as exc:
            return _forbidden(exc)
        answers, _created = ApplicationAnswers.objects.get_or_create(user=request.user)
        serializer = ApplicationAnswersSerializer(answers, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        return Response(ApplicationAnswersSerializer(serializer.save()).data)


class ApplicationListView(APIView):
    def get(self, request):
        try:
            services.ensure_available(request.user)
        except services.ApplicationsNotAvailable as exc:
            return _forbidden(exc)
        answers = services.answers_for(request.user)
        queryset = JobApplication.objects.filter(user=request.user).select_related("job")
        data = JobApplicationSerializer(queryset, many=True, context={"request": request, "answers": answers}).data
        return Response({"answers_complete": bool(answers and answers.is_complete), "applications": data})


class JobApplicationView(APIView):
    """GET stato e azioni; POST crea (swipe a destra / "Candidati"); PATCH
    esito dopo l'invio; DELETE rimuove (swipe a sinistra / Annulla)."""

    def _job(self, request, pk):
        return get_object_or_404(Job, pk=pk, user=request.user)

    def get(self, request, pk):
        try:
            services.ensure_available(request.user)
        except services.ApplicationsNotAvailable as exc:
            return _forbidden(exc)
        application = get_object_or_404(JobApplication, job=self._job(request, pk))
        return Response(_payload(request, application))

    def post(self, request, pk):
        try:
            application, created = services.create_application(request.user, self._job(request, pk))
        except services.ApplicationsNotAvailable as exc:
            return _forbidden(exc)
        # `created` dice alla PWA se offrire "Annulla" (un doppio swipe non
        # deve poter cancellare una candidatura già esistente).
        data = {**_payload(request, application), "created": created}
        return Response(data, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)

    def patch(self, request, pk):
        try:
            services.ensure_available(request.user)
        except services.ApplicationsNotAvailable as exc:
            return _forbidden(exc)
        application = get_object_or_404(JobApplication, job=self._job(request, pk))
        params = OutcomeSerializer(data=request.data)
        params.is_valid(raise_exception=True)
        try:
            services.set_outcome(application, params.validated_data["status"])
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        return Response(_payload(request, application))

    def delete(self, request, pk):
        application = get_object_or_404(JobApplication, job=self._job(request, pk))
        services.remove_application(application)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ApplicationCvView(APIView):
    """"Generalo tu" (A31): CV in background; quota o credito riservati subito,
    una volta sola. 202 con la candidatura aggiornata."""

    def post(self, request, pk):
        try:
            services.ensure_available(request.user)
        except services.ApplicationsNotAvailable as exc:
            return _forbidden(exc)
        application = get_object_or_404(JobApplication, job__pk=pk, user=request.user)
        try:
            start_background_cv_generation(application.job)
        except ManualGenerationRejected as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        application.refresh_from_db()
        return Response(_payload(request, application), status=status.HTTP_202_ACCEPTED)


class ApplicationCoverLetterSkipView(APIView):
    def post(self, request, pk):
        try:
            services.ensure_available(request.user)
        except services.ApplicationsNotAvailable as exc:
            return _forbidden(exc)
        application = get_object_or_404(JobApplication, job__pk=pk, user=request.user)
        application.cover_letter_skipped = request.data.get("skipped", True) is not False
        application.save(update_fields=["cover_letter_skipped", "updated_at"])
        return Response(_payload(request, application))


class ApplicationSubmittedView(APIView):
    """"Hai inviato la candidatura?" → Sì (A33)."""

    def post(self, request, pk):
        try:
            services.ensure_available(request.user)
        except services.ApplicationsNotAvailable as exc:
            return _forbidden(exc)
        application = get_object_or_404(JobApplication, job__pk=pk, user=request.user)
        return Response(_payload(request, services.confirm_submitted(application)))
