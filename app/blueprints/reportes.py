"""Reportes blueprint — aggregations that don't fit any single resource."""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from flask import Blueprint, flash, render_template, request

from app.auth import login_required
from db import get_supabase

bp = Blueprint('reportes', __name__)
logger = logging.getLogger(__name__)


def _aggregate_por_vendedor(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group ventas rows by ``farmaceutico`` and produce per-operator aggregates."""
    buckets: dict[str, dict[str, float]] = defaultdict(lambda: {'count': 0, 'units': 0, 'total': 0.0})
    for v in rows:
        name = (v.get('farmaceutico') or '').strip() or '— Sin asignar —'
        cant = int(v.get('cantidad') or 0)
        precio = float(v.get('precio_unitario') or 0)
        buckets[name]['count'] += 1
        buckets[name]['units'] += cant
        buckets[name]['total'] += cant * precio

    ranking: list[dict[str, Any]] = []
    for name, agg in buckets.items():
        count = int(agg['count'])
        ranking.append(
            {
                'name': name,
                'count': count,
                'units': int(agg['units']),
                'total': float(agg['total']),
                'avg': float(agg['total']) / count if count else 0.0,
            }
        )
    ranking.sort(key=lambda r: r['total'], reverse=True)
    return ranking


@bp.route('/vendedores')
@login_required
def vendedores() -> str:
    """Ranking de vendedores por monto vendido en la ventana seleccionada."""
    today = date.today()
    allowed_windows = (7, 30, 90)
    try:
        window_days = int(request.args.get('dias') or 30)
    except (TypeError, ValueError):
        window_days = 30
    if window_days not in allowed_windows:
        window_days = 30
    since = today - timedelta(days=window_days - 1)

    ranking: list[dict[str, Any]] = []
    total_general = 0.0
    total_ventas = 0
    try:
        db = get_supabase()
        resp = (
            db.table('ventas')
            .select('farmaceutico,cantidad,precio_unitario')
            .gte('fecha', f'{since.isoformat()}T00:00:00')
            .execute()
        )
        rows = list(resp.data or [])
        ranking = _aggregate_por_vendedor(rows)
        total_general = sum(r['total'] for r in ranking)
        total_ventas = sum(r['count'] for r in ranking)
    except Exception as exc:
        logger.warning('reportes.vendedores failed: %s', exc)
        flash(f'No se pudo cargar el ranking: {exc}', 'danger')

    podium = ranking[:3]
    resto = ranking[3:]
    logger.info('reportes.vendedores window=%s ventas=%s', window_days, total_ventas)

    return render_template(
        'reportes/vendedores.html',
        podium=podium,
        resto=resto,
        total_general=total_general,
        total_ventas=total_ventas,
        window_days=window_days,
        since=since.strftime('%d/%m/%Y'),
        today=today.strftime('%d/%m/%Y'),
    )
