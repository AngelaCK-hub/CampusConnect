"""Student event discovery, registration, and dashboard blueprint."""

from flask import Blueprint

events_bp = Blueprint("events", __name__)

from app.events import routes  # noqa: E402, F401
