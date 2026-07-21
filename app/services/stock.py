"""Stock operations: transition detection + webhook notifications + stock mutation."""

from __future__ import annotations

import logging
import os
from typing import Any

import requests

from db import get_supabase
from webhooks import notify_stock_critico

logger = logging.getLogger(__name__)


def _fetch_product(producto_id: int) -> dict[str, Any] | None:
    db = get_supabase()
    resp = db.table('productos').select('*').eq('id', producto_id).single().execute()
    return resp.data or None


def _classify_transition(old_status: str, new_status: str) -> str | None:
    """Return a webhook status token if (old_status -> new_status) is a noteworthy transition,
    else None. We notify on:
      - entry into BAJO   (from OK)
      - entry into CRITICO (from OK or BAJO)
      - entry into SIN_STOCK (from OK, BAJO, or CRITICO)
      - recovery to OK (from BAJO, CRITICO, or SIN_STOCK)
    We do NOT notify on:
      - any transition that doesn't change status (idempotent edits)
      - transitions within the same severity bucket (e.g. CRITICO -> CRITICO when qty changes)
    """
    if old_status == new_status:
        return None

    # Going from healthy to worse
    if new_status == 'SIN_STOCK' and old_status in ('OK', 'BAJO', 'CRITICO'):
        return 'SIN STOCK'
    if new_status == 'CRITICO' and old_status in ('OK', 'BAJO'):
        return 'CRITICO'
    if new_status == 'BAJO' and old_status == 'OK':
        return 'BAJO'

    # Going from bad to healthy
    if new_status == 'OK' and old_status in ('BAJO', 'CRITICO', 'SIN_STOCK'):
        return 'RECUPERADO'

    return None


def check_and_notify_transition(
    producto_id: int,
    old_stock: int,
    old_minimo: int,
    old_reorden: int,
) -> str | None:
    """Fetch the current product, compute the new status, fire the webhook if a
    noteworthy transition occurred.

    Returns the webhook status token that was fired (or None).

    Fails silently on any DB error (logged). Never raises — this is best-effort
    notification, not a critical path.
    """
    from app.utils import stock_status

    try:
        product = _fetch_product(producto_id)
        if not product:
            logger.warning('check_and_notify_transition: producto %s not found', producto_id)
            return None

        old_status = stock_status(old_stock, old_minimo, old_reorden)
        new_status = stock_status(
            int(product.get('stock_actual') or 0),
            int(product.get('stock_minimo') or 0),
            int(product.get('punto_reorden') or 0),
        )

        webhook_status = _classify_transition(old_status, new_status)
        if webhook_status:
            notify_stock_critico(product, webhook_status)
            logger.info(
                'stock transition fired webhook: producto %s, %s -> %s, status=%s',
                producto_id,
                old_status,
                new_status,
                webhook_status,
            )
            return webhook_status
        return None
    except Exception as exc:
        logger.warning('check_and_notify_transition failed for producto %s: %s', producto_id, exc)
        return None


def notify_venta(venta: dict[str, Any], producto: dict[str, Any]) -> bool:
    """Notify n8n on EVERY successful sale. Reuses N8N_WEBHOOK_STOCK_URL.
    Payload distinguishes sales via 'evento' = 'VENTA' so the receiver can branch.
    status field reflects the resulting stock severity (OK / BAJO / CRITICO / SIN_STOCK).
    """
    url = os.getenv('N8N_WEBHOOK_STOCK_URL')
    if not url:
        logger.debug('N8N_WEBHOOK_STOCK_URL not configured; skipping venta webhook')
        return False

    from app.utils import stock_status

    cantidad = int(venta.get('cantidad') or 0)
    precio = float(venta.get('precio_unitario') or 0)
    stock_actual = int(producto.get('stock_actual') or 0)
    stock_minimo = int(producto.get('stock_minimo') or 0)
    stock_reorden = int(producto.get('punto_reorden') or 0)

    payload = {
        'evento': 'VENTA',
        'status': stock_status(stock_actual, stock_minimo, stock_reorden),
        'venta_id': venta.get('id'),
        'fecha': venta.get('fecha'),
        'producto_id': producto.get('id'),
        'producto_nombre': producto.get('nombre'),
        'codigo_barras': producto.get('codigo_barras'),
        'cantidad': cantidad,
        'precio_unitario': precio,
        'monto_total': round(cantidad * precio, 2),
        'obra_social': venta.get('obra_social'),
        'metodo_pago': venta.get('metodo_pago'),
        'farmaceutico': venta.get('farmaceutico'),
        'stock_actual': stock_actual,
        'stock_minimo': stock_minimo,
        'punto_reorden': stock_reorden,
    }
    try:
        response = requests.post(url, json=payload, timeout=5)
        response.raise_for_status()
        logger.info('n8n venta webhook delivered: venta_id=%s status=%s', venta.get('id'), payload['status'])
        return True
    except Exception as exc:
        logger.warning('n8n venta webhook failed: %s', exc)
        return False


def adjust_stock(producto_id: int, delta: int) -> None:
    """Apply a stock delta to a product and bump fecha_ultima_venta if positive
    (a sale just happened). Caller is responsible for capturing old_stock BEFORE
    calling this so they can later call check_and_notify_transition.

    Does NOT trigger the webhook — caller does that with the helper above.
    """
    from datetime import datetime, timezone

    try:
        product = _fetch_product(producto_id)
        if not product:
            logger.warning('adjust_stock: producto %s not found', producto_id)
            return
        old_stock = int(product.get('stock_actual') or 0)
        new_stock = max(0, old_stock + delta)
        payload: dict[str, Any] = {'stock_actual': new_stock}
        if delta < 0:
            payload['fecha_ultima_venta'] = datetime.now(timezone.utc).isoformat()
        get_supabase().table('productos').update(payload).eq('id', producto_id).execute()
    except Exception as exc:
        logger.exception('adjust_stock failed for producto %s: %s', producto_id, exc)
        raise
