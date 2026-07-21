"""n8n webhook helpers."""

from __future__ import annotations

import logging
import os
from typing import Any

import requests

logger = logging.getLogger(__name__)


def notify_stock_critico(producto: dict[str, Any], status: str) -> bool:
    """Notify n8n when a product transitions to a low-stock state.

    Args:
        producto: Product record (must include id, nombre, stock_* fields).
        status: One of 'BAJO' or 'CRITICO'.

    Returns:
        True if the webhook was delivered, False otherwise (no URL set or error).
    """
    url = os.getenv('N8N_WEBHOOK_STOCK_URL')
    if not url:
        logger.debug('N8N_WEBHOOK_STOCK_URL not configured; skipping webhook')
        return False

    payload = {
        'producto_id': producto.get('id'),
        'nombre': producto.get('nombre'),
        'codigo_barras': producto.get('codigo_barras'),
        'stock_actual': producto.get('stock_actual'),
        'stock_minimo': producto.get('stock_minimo'),
        'punto_reorden': producto.get('punto_reorden'),
        'status': status,
        'laboratorio': producto.get('laboratorio'),
        'proveedor_id': producto.get('proveedor_id'),
    }

    try:
        response = requests.post(url, json=payload, timeout=5)
        response.raise_for_status()
        logger.info('n8n stock webhook delivered for producto %s (%s)', producto.get('id'), status)
        return True
    except Exception as exc:
        logger.warning('n8n stock webhook failed: %s', exc)
        return False
