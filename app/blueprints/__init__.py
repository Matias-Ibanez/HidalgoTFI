"""Blueprints package."""

from app.blueprints.auth import bp as auth_bp
from app.blueprints.clientes_alerta import bp as clientes_alerta_bp
from app.blueprints.dashboard import bp as dashboard_bp
from app.blueprints.obras_sociales import bp as obras_sociales_bp
from app.blueprints.ordenes_compra import bp as ordenes_compra_bp
from app.blueprints.productos import bp as productos_bp
from app.blueprints.proveedores import bp as proveedores_bp
from app.blueprints.recetas import bp as recetas_bp
from app.blueprints.reportes import bp as reportes_bp
from app.blueprints.ventas import bp as ventas_bp
from app.blueprints.webhooks import bp as webhooks_bp

__all__ = [
    'auth_bp',
    'clientes_alerta_bp',
    'dashboard_bp',
    'obras_sociales_bp',
    'ordenes_compra_bp',
    'productos_bp',
    'proveedores_bp',
    'recetas_bp',
    'reportes_bp',
    'ventas_bp',
    'webhooks_bp',
]
