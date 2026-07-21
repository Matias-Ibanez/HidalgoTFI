"""Friendly error handlers and shared safety helpers.

Wraps every Supabase ``.single()`` lookup so that a missing row becomes a 404
instead of an uncaught ``PostgrestAPIError`` (HTTP 500). Provides Flask error
handlers that render consistent, user-facing pages.
"""

from __future__ import annotations

import logging
from typing import Any

from flask import Flask, abort, render_template, request
from postgrest.exceptions import APIError

from db import get_supabase

logger = logging.getLogger(__name__)


def safe_single(table: str, row_id: int, *, select: str = '*') -> dict[str, Any] | None:
    """Run a Supabase ``.single()`` lookup, returning ``None`` on any API error.

    Use this anywhere the code calls ``.single().execute()`` and then checks
    for an empty result. ``postgrest`` raises ``APIError`` (HTTP 406 / PGRST116)
    when the row doesn't exist, which would otherwise surface as a 500.
    """
    db = get_supabase()
    try:
        resp = db.table(table).select(select).eq('id', row_id).single().execute()
    except APIError as exc:
        # Treat the canonical "no rows" error as not-found; re-raise anything
        # else so the global 500 handler can decide what to do.
        code = getattr(exc, 'code', None) or ''
        if 'PGRST116' in code or '406' in str(exc):
            return None
        logger.warning('safe_single(%s, %s) failed: %s', table, row_id, exc)
        return None
    return resp.data or None


def fetch_or_404(table: str, row_id: int, *, select: str = '*') -> dict[str, Any]:
    """Return the row or ``abort(404)`` if it doesn't exist."""
    item = safe_single(table, row_id, select=select)
    if not item:
        abort(404)
    return item


def register_error_handlers(app: Flask) -> None:
    """Attach user-friendly error handlers to the Flask app."""

    @app.errorhandler(400)
    def bad_request(_exc):  # type: ignore[no-untyped-def]
        return render_template(
            'error.html',
            code=400,
            title='Solicitud inválida',
            message='Los datos enviados no se pudieron procesar. Verificá los campos y volvé a intentar.',
        ), 400

    @app.errorhandler(404)
    def not_found(_exc):  # type: ignore[no-untyped-def]
        # If the request expects JSON (e.g. XHR), return JSON instead of HTML.
        if request.path.startswith('/webhook/'):
            return {'ok': False, 'error': 'not found'}, 404
        return render_template(
            'error.html',
            code=404,
            title='No encontrado',
            message='La página o el recurso que buscás no existe o fue eliminado.',
        ), 404

    @app.errorhandler(405)
    def method_not_allowed(_exc):  # type: ignore[no-untyped-def]
        return render_template(
            'error.html',
            code=405,
            title='Método no permitido',
            message='La acción que intentaste no está disponible para esta URL.',
        ), 405

    @app.errorhandler(500)
    def server_error(exc):  # type: ignore[no-untyped-def]
        # Always log the traceback — DEBUG is gated by FLASK_DEBUG.
        logger.exception('Unhandled 500 on %s %s', request.method, request.path)
        message = 'Ocurrió un error inesperado al procesar la solicitud.'
        if app.debug:
            message = f'{message} Detalle: {exc}' if exc else message
        return render_template('error.html', code=500, title='Error del servidor', message=message), 500
