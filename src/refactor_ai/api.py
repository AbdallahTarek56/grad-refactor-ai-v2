"""Backward-compatible entry point for the FastAPI application."""

from api.app import app
from core.schemas import CodeInput as AnalysisRequest

__all__ = ["app", "AnalysisRequest", "create_app"]


def create_app(*args, **kwargs):
    """Build the pre-v2 application kept for the restored legacy tests."""
    from refactor_ai.legacy_api import create_app as _create_app

    return _create_app(*args, **kwargs)
