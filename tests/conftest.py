import pytest

from app.core.config import settings


@pytest.fixture(autouse=True)
def isolate_legacy_gateway_tests(monkeypatch):
    """Legacy protocol/unit tests deliberately do not require history persistence."""
    monkeypatch.setattr(settings, "fleet_store_enabled", False)
