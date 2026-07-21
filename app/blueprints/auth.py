"""Auth blueprint — login / logout routes for the lightweight session identity."""

from __future__ import annotations

import logging

from flask import Blueprint, current_app, flash, redirect, render_template, request, session, url_for

from app.auth import SESSION_USER_KEY, list_users

bp = Blueprint('auth', __name__)
logger = logging.getLogger(__name__)


@bp.route('/login', methods=['GET', 'POST'])
def login():
    """Pick an operator from the configured list. No password."""
    users = list_users()
    if not users:
        # Configuration drift — let the operator see exactly what's missing.
        flash(
            'No hay usuarios configurados. Definí FARMACIA_USERS en .env '
            '(ej: FARMACIA_USERS="Lucía,Mati,Carla").',
            'warning',
        )
    target = request.values.get('name', '').strip()
    if request.method == 'POST':
        if target in users:
            session[SESSION_USER_KEY] = target
            flash(f'Bienvenido/a {target}.', 'success')
            nxt = request.args.get('next') or url_for('dashboard.index')
            # Only honor same-origin redirects.
            if not nxt.startswith('/'):
                nxt = url_for('dashboard.index')
            return redirect(nxt)
        flash(f'"{target}" no está en la lista de usuarios.', 'danger')
        logger.info('login attempt with unknown name: %r', target)
    return render_template('auth/login.html', users=users, target=target)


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
