"""Turns the errors the API raises into JSON the React app can show."""

from django.core.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import exception_handler

from workspace.service import WorkspaceError


def handle_exception(exc, context):
    if isinstance(exc, WorkspaceError):
        return Response({"error": str(exc)}, status=400)
    if isinstance(exc, ValidationError):
        return Response({"error": " ".join(exc.messages)}, status=400)
    response = exception_handler(exc, context)
    if response is not None and isinstance(response.data, dict) and "detail" in response.data:
        response.data = {"error": str(response.data["detail"])}
    return response
