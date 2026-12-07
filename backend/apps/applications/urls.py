from django.urls import path

from .views import (
    ApplicationAnswersView,
    ApplicationCoverLetterSkipView,
    ApplicationCvView,
    ApplicationListView,
    ApplicationSubmittedView,
    JobApplicationView,
)

urlpatterns = [
    path("application-answers/", ApplicationAnswersView.as_view(), name="application-answers"),
    path("applications/", ApplicationListView.as_view(), name="application-list"),
    path("jobs/<int:pk>/application/", JobApplicationView.as_view(), name="job-application"),
    path("jobs/<int:pk>/application/cv/", ApplicationCvView.as_view(), name="job-application-cv"),
    path("jobs/<int:pk>/application/cover-letter/skip/", ApplicationCoverLetterSkipView.as_view(), name="job-application-cover-skip"),
    path("jobs/<int:pk>/application/submitted/", ApplicationSubmittedView.as_view(), name="job-application-submitted"),
]
