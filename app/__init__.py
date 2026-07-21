"""Flask application factory."""

from __future__ import annotations

import logging

from flask import Flask

from app import auth as auth_helpers
from app.errors import register_error_handlers
from app.utils import format_currency
from config import Config

logger = logging.getLogger(__name__)


def create_app(config_class: type = Config) -> Flask:
    """Create and configure the Flask application."""
    app = Flask(__name__, template_folder='../templates', static_folder='../static')
    app.config.from_object(config_class)
    app.secret_key = app.config['SECRET_KEY']

    logging.basicConfig(
        level=logging.DEBUG if app.config['DEBUG'] else logging.INFO,
        format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
    )

    # Fail-fast on missing critical config — but only outside DEBUG so devs can
    # still load the page and read the helpful error in the rendered flash.
    if not app.config['DEBUG']:
        try:
            Config.validate()
        except RuntimeError as exc:
            logger.error('Configuration invalid: %s', exc)

    app.jinja_env.filters['ars'] = format_currency

    auth_helpers.init_app(app)
    register_error_handlers(app)
    _register_blueprints(app)

    @app.route('/healthz')
    def healthz() -> tuple[str, int]:
        return 'ok', 200

    return app


def _register_blueprints(app: Flask) -> None:
    from app.blueprints import (
        auth_bp,
        clientes_alerta_bp,
        dashboard_bp,
        obras_sociales_bp,
        ordenes_compra_bp,
        productos_bp,
        proveedores_bp,
        recetas_bp,
        reportes_bp,
        ventas_bp,
        webhooks_bp,
    )

    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(proveedores_bp, url_prefix='/proveedores')
    app.register_blueprint(productos_bp, url_prefix='/productos')
    app.register_blueprint(ventas_bp, url_prefix='/ventas')
    app.register_blueprint(recetas_bp, url_prefix='/recetas')
    app.register_blueprint(obras_sociales_bp, url_prefix='/obras-sociales')
    app.register_blueprint(clientes_alerta_bp, url_prefix='/clientes-alerta')
    app.register_blueprint(ordenes_compra_bp, url_prefix='/ordenes-compra')
    app.register_blueprint(reportes_bp, url_prefix='/reportes')
    app.register_blueprint(webhooks_bp, url_prefix='/webhook')
