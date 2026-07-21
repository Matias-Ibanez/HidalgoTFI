"""Shared pytest fixtures.

These tests avoid hitting Supabase by default. Each test that needs the app
can ask for the ``app`` or ``client`` fixture; they are configured with safe
defaults and can be overridden with monkeypatch / dependency injection.
"""

from __future__ import annotations

import os
from typing import Any

import pytest

os.environ.setdefault('SUPABASE_URL', 'http://localhost:54321')
os.environ.setdefault('SUPABASE_KEY', 'dummy-key-for-tests')
os.environ.setdefault('FLASK_SECRET_KEY', 'test-secret-do-not-use-in-prod')
os.environ.setdefault('FLASK_DEBUG', 'true')


@pytest.fixture
def app(monkeypatch: pytest.MonkeyPatch) -> Any:
    # Reset the supabase singleton so each test gets a fresh, predictable state.
    from db import reset_client

    reset_client()

    from app import create_app

    flask_app = create_app()
    flask_app.config['TESTING'] = True
    flask_app.config['WTF_CSRF_ENABLED'] = False
    return flask_app


@pytest.fixture
def client(app: Any):
    return app.test_client()
