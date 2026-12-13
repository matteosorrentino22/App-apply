from django.urls import path

from .views import (
    ApplicationAnswersView,
    ApplicationByHandView,
    ApplicationFormLinkView,
    ApplicationCancelView,
    ApplicationQuestionsView,
    ApplicationRetryView,
    ApplicationSendView,
    ApplicationCoverLetterSkipView,
    ApplicationCvView,
    ApplicationListView,
    ApplicationNotReceivedView,
    ApplicationSubmittedView,
    JobApplicationView,
    PortalCredentialDetailView,
    PortalCredentialListView,
)

urlpatterns = [
    path("application-answers/", ApplicationAnswersView.as_view(), name="application-answers"),
    path("applications/", ApplicationListView.as_view(), name="application-list"),
    # Sprint 95 (strada A): accessi ai portali salvati dall'utente.
    path("portal-credentials/", PortalCredentialListView.as_view(), name="portal-credentials"),
    path("portal-credentials/<int:pk>/", PortalCredentialDetailView.as_view(), name="portal-credential"),
    path("jobs/<int:pk>/application/", JobApplicationView.as_view(), name="job-application"),
    path("jobs/<int:pk>/application/cv/", ApplicationCvView.as_view(), name="job-application-cv"),
    path("jobs/<int:pk>/application/cover-letter/skip/", ApplicationCoverLetterSkipView.as_view(), name="job-application-cover-skip"),
    path("jobs/<int:pk>/application/submitted/", ApplicationSubmittedView.as_view(), name="job-application-submitted"),
    # Sprint 94: "È arrivata l'email di conferma?" → No.
    path("jobs/<int:pk>/application/not-received/", ApplicationNotReceivedView.as_view(), name="job-application-not-received"),
    # Sprint 91: agente.
    path("jobs/<int:pk>/application/questions/", ApplicationQuestionsView.as_view(), name="job-application-questions"),
    path("jobs/<int:pk>/application/send/", ApplicationSendView.as_view(), name="job-application-send"),
    path("jobs/<int:pk>/application/cancel/", ApplicationCancelView.as_view(), name="job-application-cancel"),
    path("jobs/<int:pk>/application/retry/", ApplicationRetryView.as_view(), name="job-application-retry"),
    # Sprint 92: link al modulo incollato dall'utente e "La faccio a mano".
    path("jobs/<int:pk>/application/form-link/", ApplicationFormLinkView.as_view(), name="job-application-form-link"),
    path("jobs/<int:pk>/application/by-hand/", ApplicationByHandView.as_view(), name="job-application-by-hand"),
]
