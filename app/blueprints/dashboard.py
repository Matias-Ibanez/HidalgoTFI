"""Dashboard blueprint — KPI cards and charts."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from flask import Blueprint, flash, render_template

from app.utils import stock_status
from db import get_supabase

bp = Blueprint('dashboard', __name__)


def _safe(resp: Any) -> list[dict[str, Any]]:
    return list(resp.data or [])


@bp.route('/')
def index() -> str:
    today = date.today()

    ventas_hoy: list[dict[str, Any]] = []
    productos: list[dict[str, Any]] = []
    clientes_espera_count = 0
    ventas_7d: list[dict[str, Any]] = []
    top_raw: list[dict[str, Any]] = []

    try:
        db = get_supabase()

        try:
            ventas_hoy_resp = (
                db.table('ventas')
                .select('cantidad,precio_unitario,fecha')
                .gte('fecha', f'{today.isoformat()}T00:00:00')
                .lte('fecha', f'{today.isoformat()}T23:59:59')
                .execute()
            )
            ventas_hoy = _safe(ventas_hoy_resp)
        except Exception as exc:
            flash(f'No se pudo cargar ventas de hoy: {exc}', 'warning')

        try:
            productos_resp = (
                db.table('productos')
                .select('id,nombre,categoria,stock_actual,stock_minimo,punto_reorden,activo')
                .eq('activo', True)
                .execute()
            )
            productos = _safe(productos_resp)
        except Exception as exc:
            flash(f'No se pudo cargar el catálogo: {exc}', 'warning')

        try:
            clientes_espera_resp = (
                db.table('clientes_alerta').select('id', count='exact').eq('estado', 'pendiente').execute()
            )
            clientes_espera_count = clientes_espera_resp.count or 0
        except Exception as exc:
            flash(f'No se pudo cargar la lista de espera: {exc}', 'warning')

        seven_days_ago = today - timedelta(days=6)
        try:
            ventas_7d_resp = (
                db.table('ventas')
                .select('fecha,cantidad,precio_unitario')
                .gte('fecha', f'{seven_days_ago.isoformat()}T00:00:00')
                .execute()
            )
            ventas_7d = _safe(ventas_7d_resp)
        except Exception as exc:
            flash(f'No se pudo cargar el historial de ventas: {exc}', 'warning')

        thirty_days_ago = today - timedelta(days=30)
        try:
            top_resp = (
                db.table('ventas')
                .select('producto_id,cantidad')
                .gte('fecha', f'{thirty_days_ago.isoformat()}T00:00:00')
                .execute()
            )
            top_raw = _safe(top_resp)
        except Exception as exc:
            flash(f'No se pudo cargar el top de productos: {exc}', 'warning')
    except Exception:
        # Connection-level failure (Supabase unreachable / no env). Render with
        # empty data so the page still loads and the user can see the menu.
        flash('No se pudo conectar con la base de datos. Verificá la configuración.', 'danger')

    ventas_hoy_count = len(ventas_hoy)
    monto_ventas_hoy = sum((v.get('cantidad') or 0) * (v.get('precio_unitario') or 0) for v in ventas_hoy)
    ticket_promedio_hoy = monto_ventas_hoy / ventas_hoy_count if ventas_hoy_count else 0.0

    stock_critico_count = sum(
        1 for p in productos if (p.get('stock_actual') or 0) <= (p.get('stock_minimo') or 0)
    )

    # --- Chart 1: ventas últimos 7 días (line) ---
    seven_days_ago = today - timedelta(days=6)
    daily_totals: dict[str, float] = defaultdict(float)
    for v in ventas_7d:
        f = v.get('fecha')
        if not f:
            continue
        day = str(f)[:10]
        daily_totals[day] += (v.get('cantidad') or 0) * (v.get('precio_unitario') or 0)
    chart_days: list[str] = []
    chart_montos: list[float] = []
    for i in range(7):
        d = seven_days_ago + timedelta(days=i)
        chart_days.append(d.strftime('%d/%m'))
        chart_montos.append(round(daily_totals.get(d.isoformat(), 0.0), 2))

    # --- Chart 2: top 10 productos últimos 30 días (horizontal bar) ---
    product_totals: dict[int, int] = defaultdict(int)
    for v in top_raw:
        pid = v.get('producto_id')
        if pid is None:
            continue
        product_totals[int(pid)] += int(v.get('cantidad') or 0)
    top_names: list[str] = []
    top_qtys: list[int] = []
    if product_totals:
        try:
            db = get_supabase()
            names_resp = (
                db.table('productos').select('id,nombre').in_('id', list(product_totals.keys())).execute()
            )
            name_map = {p['id']: p.get('nombre') or 'Desconocido' for p in _safe(names_resp)}
        except Exception:
            name_map = {}
        for pid, qty in sorted(product_totals.items(), key=lambda kv: kv[1], reverse=True)[:10]:
            top_names.append(name_map.get(pid, 'Desconocido'))
            top_qtys.append(qty)

    # --- Chart 3: stock por categoría (doughnut) ---
    cat_counts: dict[str, int] = defaultdict(int)
    for p in productos:
        cat = (p.get('categoria') or 'Sin categoría').strip() or 'Sin categoría'
        cat_counts[cat] += 1
    chart_categorias: list[str] = list(cat_counts.keys())
    chart_categorias_values: list[int] = list(cat_counts.values())

    # --- Chart 4: estado de stock (doughnut) ---
    status_counts: dict[str, int] = defaultdict(int)
    for p in productos:
        s = stock_status(p.get('stock_actual') or 0, p.get('stock_minimo') or 0, p.get('punto_reorden') or 0)
        status_counts[s] += 1
    chart_status_labels = ['OK', 'BAJO', 'CRÍTICO', 'SIN STOCK']
    chart_status_values = [status_counts.get(k, 0) for k in ('OK', 'BAJO', 'CRITICO', 'SIN_STOCK')]

    return render_template(
        'dashboard.html',
        ventas_hoy_count=ventas_hoy_count,
        monto_ventas_hoy=monto_ventas_hoy,
        ticket_promedio_hoy=ticket_promedio_hoy,
        stock_critico_count=stock_critico_count,
        clientes_espera_count=clientes_espera_count,
        chart_days=chart_days,
        chart_montos=chart_montos,
        top_names=top_names,
        top_qtys=top_qtys,
        chart_categorias=chart_categorias,
        chart_categorias_values=chart_categorias_values,
        chart_status_labels=chart_status_labels,
        chart_status_values=chart_status_values,
        today=today.strftime('%d/%m/%Y'),
        hay_productos=bool(productos),
        hay_ventas=bool(ventas_hoy or ventas_7d),
    )
