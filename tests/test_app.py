"""Smoke tests for the Flask app: error handlers, healthcheck, dashboard fallback."""

from __future__ import annotations

from unittest.mock import patch


def test_healthz_ok(client):
    resp = client.get('/healthz')
    assert resp.status_code == 200
    assert resp.data == b'ok'


def test_dashboard_renders_even_when_supabase_unreachable(client):
    """Dashboard must always render — empty state is acceptable when the DB is down."""
    with patch('app.blueprints.dashboard.get_supabase', side_effect=RuntimeError('no supabase')):
        resp = client.get('/')
    assert resp.status_code == 200
    assert b'Resumen del d\xc3\xada' in resp.data  # "Resumen del día"


def test_unknown_url_returns_friendly_404(client):
    resp = client.get('/this-does-not-exist')
    assert resp.status_code == 404
    assert b'No encontrado' in resp.data


def test_method_not_allowed_returns_friendly_405(client):
    # GET on /proveedores/nuevo doesn't exist (only POST does)
    # but /proveedores/1/eliminar requires POST.
    resp = client.get('/proveedores/1/eliminar')
    assert resp.status_code == 405
    assert b'M\xc3\xa9todo no permitido' in resp.data or b'No encontrado' in resp.data


def test_ars_jinja_filter_is_registered(app):
    """format_currency is exposed as the |ars filter to templates."""
    assert 'ars' in app.jinja_env.filters
    assert app.jinja_env.filters['ars'](1234.5) == '$1.234,50'
