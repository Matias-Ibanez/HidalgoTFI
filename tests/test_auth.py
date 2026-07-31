"""Auth + identity tests — login flow, current_user injection, login_required."""

from __future__ import annotations

import pytest

from app.blueprints.auth import FARMACIA_TFI_PASSWORD


@pytest.fixture
def users(monkeypatch: pytest.MonkeyPatch):
    # Kept for backward compatibility — login no longer reads it, but other
    # tests rely on it being set so the rest of the app can resolve identity.
    monkeypatch.setenv('FARMACIA_USERS', 'Lucia,Mati,Carla')
    return ['Lucia', 'Mati', 'Carla']


def test_login_required_redirects_anonymous_user(client):
    resp = client.get('/ventas/nuevo', follow_redirects=False)
    assert resp.status_code == 302
    assert '/login' in resp.headers['Location']


def test_login_get_renders_form(client):
    resp = client.get('/login')
    assert resp.status_code == 200
    assert b'name="username"' in resp.data
    assert b'name="password"' in resp.data


def test_login_with_valid_credentials_sets_session(client, users):
    resp = client.post(
        '/login',
        data={'username': 'Lucia', 'password': FARMACIA_TFI_PASSWORD},
        follow_redirects=False,
    )
    assert resp.status_code == 302
    # The session cookie is set on the response.
    assert 'session' in resp.headers.get('Set-Cookie', '')

    # Subsequent request sees the user.
    with client.session_transaction() as sess:
        assert sess.get('user') == 'Lucia'


def test_login_with_wrong_password_rejects(client, users):
    resp = client.post(
        '/login',
        data={'username': 'Lucia', 'password': 'wrong'},
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b'Contrase\xc3\xb1a incorrecta' in resp.data


def test_login_with_missing_username_rejects(client, users):
    resp = client.post(
        '/login',
        data={'username': '', 'password': FARMACIA_TFI_PASSWORD},
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b'nombre de usuario' in resp.data


def test_logout_clears_session(client, users):
    client.post('/login', data={'username': 'Mati', 'password': FARMACIA_TFI_PASSWORD})
    resp = client.post('/logout', follow_redirects=False)
    assert resp.status_code == 302
    with client.session_transaction() as sess:
        assert 'user' not in sess


def test_current_user_in_template(client, users):
    client.post('/login', data={'username': 'Carla', 'password': FARMACIA_TFI_PASSWORD})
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
    client.post(
        '/login',
        data={'username': 'Lucia', 'password': FARMACIA_TFI_PASSWORD},
        follow_redirects=False,
    )
    # Manually redirect to /ventas/nuevo with the next preserved.
    resp = client.post(
        '/login?next=/ventas/nuevo',
        data={'username': 'Lucia', 'password': FARMACIA_TFI_PASSWORD},
        follow_redirects=False,
    )
    assert resp.status_code == 302
    assert resp.headers['Location'].endswith('/ventas/nuevo')

