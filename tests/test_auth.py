"""Auth + identity tests — login flow, current_user injection, login_required."""

from __future__ import annotations

import pytest


@pytest.fixture
def users(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv('FARMACIA_USERS', 'Lucia,Mati,Carla')
    return ['Lucia', 'Mati', 'Carla']


def test_login_required_redirects_anonymous_user(client):
    resp = client.get('/ventas/nuevo', follow_redirects=False)
    assert resp.status_code == 302
    assert '/login' in resp.headers['Location']


def test_login_get_renders_dropdown(client, users):
    resp = client.get('/login')
    assert resp.status_code == 200
    for u in users:
        assert u.encode() in resp.data


def test_login_get_shows_warning_when_no_users_configured(client, monkeypatch):
    monkeypatch.setenv('FARMACIA_USERS', '')
    resp = client.get('/login')
    assert resp.status_code == 200
    assert b'No hay usuarios configurados' in resp.data


def test_login_with_valid_name_sets_session(client, users):
    resp = client.post('/login', data={'name': 'Lucia'}, follow_redirects=False)
    assert resp.status_code == 302
    # The session cookie is set on the response.
    assert 'session' in resp.headers.get('Set-Cookie', '')

    # Subsequent request sees the user.
    with client.session_transaction() as sess:
        assert sess.get('user') == 'Lucia'


def test_login_with_unknown_name_rejects(client, users):
    resp = client.post('/login', data={'name': 'Forastero'}, follow_redirects=True)
    assert resp.status_code == 200
    assert b'no est' in resp.data  # "no está en la lista..."


def test_logout_clears_session(client, users):
    client.post('/login', data={'name': 'Mati'})
    resp = client.post('/logout', follow_redirects=False)
    assert resp.status_code == 302
    with client.session_transaction() as sess:
        assert 'user' not in sess


def test_current_user_in_template(client, users):
    client.post('/login', data={'name': 'Carla'})
    resp = client.get('/')
    assert resp.status_code == 200
    assert b'Carla' in resp.data
    assert b'Hola' in resp.data


def test_current_user_in_context(app, monkeypatch):
    """``current_user`` is exposed via context_processor, so it's available
    in every rendered template without explicit wiring."""
    from flask import session

    from app.auth import SESSION_USER_KEY, current_user

    with app.test_request_context():
        assert current_user() is None
        session[SESSION_USER_KEY] = 'Mati'
        assert current_user() == 'Mati'

    # Confirm the context_processor actually exposes ``current_user`` to templates.
    with app.test_request_context():
        session[SESSION_USER_KEY] = 'Carla'
        from flask import render_template_string

        rendered = render_template_string('{{ current_user }}')
        assert rendered == 'Carla'


def test_login_required_honors_next_param(client, users):
    resp = client.get('/ventas/nuevo', follow_redirects=False)
    assert 'next=' in resp.headers['Location']
    # Login + redirect back
    client.post('/login', data={'name': 'Lucia'}, follow_redirects=False)
    # Manually redirect to /ventas/nuevo with the next preserved.
    resp = client.post(
        '/login?next=/ventas/nuevo',
        data={'name': 'Lucia'},
        follow_redirects=False,
    )
    assert resp.status_code == 302
    assert resp.headers['Location'].endswith('/ventas/nuevo')
