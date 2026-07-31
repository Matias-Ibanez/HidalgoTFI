"""Auth blueprint — login / logout routes for the lightweight session identity."""

from __future__ import annotations

import logging

from flask import Blueprint, current_app, flash, redirect, render_template, request, session, url_for

from app.auth import SESSION_USER_KEY

# Single, hardcoded password for the MVP. Intentionally not read from env
# or hashed: this is a demo / single-tenant install where the operator
# explicitly chose a fixed shared secret.
FARMACIA_TFI_PASSWORD = 'FarmaciaTFI'

bp = Blueprint('auth', __name__)
logger = logging.getLogger(__name__)


@bp.route('/login', methods=['GET', 'POST'])
def login():
    """Username + password login. Password is the hardcoded ``FARMACIA_TFI_PASSWORD``."""
    username = request.values.get('username', '').strip()
    password = request.values.get('password', '')
    if request.method == 'POST':
        if not username:
            flash('Ingresá un nombre de usuario.', 'warning')
        elif password != FARMACIA_TFI_PASSWORD:
            flash('Contraseña incorrecta.', 'danger')
            logger.info('login attempt with wrong password for user: %r', username)
        else:
            session[SESSION_USER_KEY] = username
            flash(f'Bienvenido/a {username}.', 'success')
            nxt = request.args.get('next') or url_for('dashboard.index')
            # Only honor same-origin redirects.
            if not nxt.startswith('/'):
                nxt = url_for('dashboard.index')
            return redirect(nxt)
    return render_template('auth/login.html', target=username)


@bp.route('/logout', methods=['POST'])
def logout():
    name = session.pop(SESSION_USER_KEY, None)
    if name:
        flash(f'Sesión cerrada ({name}).', 'info')
    return redirect(url_for('auth.login'))


# Convenience for templates / view code
@bp.app_template_global()
def app_name() -> str:
    return current_app.config.get('APP_NAME', 'Farmacia Hidalgo')
