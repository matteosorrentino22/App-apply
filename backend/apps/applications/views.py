from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext as _
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.cv.manual_generation import ManualGenerationRejected, start_background_cv_generation
from apps.jobs.models import Job

from . import credentials, services
from .models import ApplicationAnswers, JobApplication, PortalCredential
from .serializers import (
    AnswerQuestionsSerializer,
    ApplicationAnswersSerializer,
    FormLinkSerializer,
    JobApplicationSerializer,
    OutcomeSerializer,
    PortalCredentialSerializer,
)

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
        saved = serializer.save()
        # Sprint 91: con le risposte complete partono le candidature pronte.
        services.maybe_start_for_user(request.user)
        return Response(ApplicationAnswersSerializer(saved).data)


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
        if application.status == JobApplication.Status.TO_COMPLETE:
            services.maybe_start(application)
            application.refresh_from_db()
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
        if application.status == JobApplication.Status.SUBMITTING:
            return Response({"detail": _("L'invio è in corso: aspetta qualche minuto.")}, status=status.HTTP_409_CONFLICT)
        try:
            services.remove_application(application)
        except services.SendLocked as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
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


class _AgentActionView(APIView):
    """Sprint 91 (A32): azioni sull'agente. 409 se lo stato non lo permette."""

    def action(self, request, application):
        raise NotImplementedError

    def post(self, request, pk):
        try:
            services.ensure_available(request.user)
        except services.ApplicationsNotAvailable as exc:
            return _forbidden(exc)
        application = get_object_or_404(JobApplication.objects.select_related("job", "user"), job__pk=pk, user=request.user)
        try:
            application = self.action(request, application)
        except services.InvalidFormLink as exc:
            return Response({"url": [str(exc)]}, status=status.HTTP_400_BAD_REQUEST)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        application.refresh_from_db()
        return Response(_payload(request, application))


class ApplicationQuestionsView(_AgentActionView):
    """"Invia le risposte e riprendi" (`candidatura-servono-risposte`)."""

    def action(self, request, application):
        params = AnswerQuestionsSerializer(data=request.data)
        params.is_valid(raise_exception=True)
        return services.answer_questions(
            application, params.validated_data["answers"], save_ids=set(params.validated_data.get("save", []))
        )


class ApplicationSendView(_AgentActionView):
    """"Invia candidatura" (`candidatura-pronta`): il clic finale lo fa il
    worker-apply."""

    def action(self, request, application):
        return services.confirm_send(application)


class ApplicationCancelView(_AgentActionView):
    def action(self, request, application):
        return services.cancel_agent(application)


class ApplicationRetryView(_AgentActionView):
    def action(self, request, application):
        return services.retry(application)


class ApplicationNotReceivedView(_AgentActionView):
    """Sprint 94: "È arrivata l'email di conferma?" → No (dopo un invio non
    confermato). Il Sì è `submitted/`."""

    def action(self, request, application):
        return services.confirmation_not_received(application)


class ApplicationFormLinkView(_AgentActionView):
    """Sprint 92 (`candidatura-serve-link`): "Usa questo link". 400 con
    l'errore sotto il campo per i link di LinkedIn o non validi."""

    def post(self, request, pk):
        params = FormLinkSerializer(data=request.data)
        params.is_valid(raise_exception=True)
        self._url = params.validated_data["url"]
        return super().post(request, pk)

    def action(self, request, application):
        with transaction.atomic():
            return services.set_form_link(application, self._url)


class ApplicationByHandView(_AgentActionView):
    """Sprint 92: "La faccio a mano" da "Serve il link"."""

    def action(self, request, application):
        return services.do_it_by_hand(application)


# Sprint 95 (Parte 4, strada A): accessi ai portali salvati dall'utente.
# 503 se la chiave di cifratura non è configurata. La password non esce mai.
MAX_PORTAL_CREDENTIALS = 50


def _credentials_unavailable():
    return Response({"detail": _("Gli accessi ai portali non sono disponibili."), "code": "credentials_unavailable"},
                    status=status.HTTP_503_SERVICE_UNAVAILABLE)


class PortalCredentialListView(APIView):
    def get(self, request):
        try:
            services.ensure_available(request.user)
        except services.ApplicationsNotAvailable as exc:
            return _forbidden(exc)
        items = PortalCredential.objects.filter(user=request.user)
        return Response({"available": credentials.available(), "credentials": PortalCredentialSerializer(items, many=True).data})

    def post(self, request):
        try:
            services.ensure_available(request.user)
        except services.ApplicationsNotAvailable as exc:
            return _forbidden(exc)
        if not credentials.available():
            return _credentials_unavailable()
        serializer = PortalCredentialSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        existing = PortalCredential.objects.filter(user=request.user, host=data["host"]).exists()
        if not existing and PortalCredential.objects.filter(user=request.user).count() >= MAX_PORTAL_CREDENTIALS:
            return Response({"detail": _("Hai raggiunto il numero massimo di accessi salvati.")}, status=status.HTTP_400_BAD_REQUEST)
        credential = credentials.save(request.user, data["host"], data["username"], data["password"])
        return Response(PortalCredentialSerializer(credential).data, status=status.HTTP_200_OK if existing else status.HTTP_201_CREATED)


class PortalCredentialDetailView(APIView):
    def delete(self, request, pk):
        try:
            services.ensure_available(request.user)
        except services.ApplicationsNotAvailable as exc:
            return _forbidden(exc)
        get_object_or_404(PortalCredential, pk=pk, user=request.user).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
