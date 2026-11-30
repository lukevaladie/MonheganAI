"""URL configuration for the games service: only the serving app."""

from django.urls import include, path

urlpatterns = [
    path("", include("serving.urls")),
]
