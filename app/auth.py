"""Lightweight session-based identity.

The MVP ships a minimal login: the operator types a username and the
shared hardcoded password (see ``app.blueprints.auth.FARMACIA_TFI_PASSWORD``).
The chosen username is kept in the Flask session and exposed as
``g.current_user`` on every request.

``FARMACIA_USERS`` and ``list_users()`` are kept for backward compatibility
with existing test fixtures, but the ``/login`` route no longer consults
them — the password gate is the only authentication check.

Use ``login_required`` to guard a view, and ``current_user()`` / ``g.current_user``
to read the active operator in views and templates.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from functools import wraps

from flask import flash, g, redirect, request, session, url_for

SESSION_USER_KEY = 'user'


def list_users() -> list[str]:
    """Return the configured user list, in declaration order, with no empties."""
    raw = os.environ.get('FARMACIA_USERS', '')
    return [u.strip() for u in raw.split(',') if u.strip()]


def current_user() -> str | None:
    """Return the active operator name, or ``None`` if not logged in."""
    return session.get(SESSION_USER_KEY)


def login_required(view: Callable) -> Callable:
    """Block anonymous access to a view. Redirects to /login otherwise."""

    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_user():
            flash('Iniciá sesión para continuar.', 'warning')
            return redirect(url_for('auth.login', next=request.path))
        return view(*args, **kwargs)

    return wrapped


def init_app(app) -> None:
    """Wire up the request hooks that inject ``g.current_user`` for templates."""

    @app.context_processor
    def _inject_user() -> dict:
        return {'current_user': current_user()}

    @app.before_request
    def _load_user() -> None:
        # Mirror current_user into g so blueprints / helpers don't need to
        # import session every time.
        g.current_user = current_user()
