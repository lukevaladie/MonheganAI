"""WebSocket routes for relay rooms, served by the platform service."""

from django.urls import re_path

from .consumers import NoSuchSocket, RoomConsumer

websocket_urlpatterns = [
    re_path(r"^relay/?$", RoomConsumer.as_asgi()),
    re_path(r"", NoSuchSocket.as_asgi()),
]
