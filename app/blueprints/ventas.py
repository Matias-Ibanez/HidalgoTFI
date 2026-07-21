"""Ventas blueprint — CRUD + chained stock decrement on insert."""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from db import get_supabase
from app.utils import PAGE_SIZE_DEFAULT, format_currency, to_float, to_int
from app.services.stock import adjust_stock, check_and_notify_transition, notify_venta

bp = Blueprint('ventas', __name__)
logger = logging.getLogger(__name__)

METODOS_PAGO = ['Efectivo', 'Tarjeta', 'Transferencia']


def _page_size() -> int:
    return PAGE_SIZE_DEFAULT


def _list_productos(db: Any) -> list[dict[str, Any]]:
    resp = (
        db.table('productos')
        .select('id,nombre,precio_venta,stock_actual,stock_minimo,punto_reorden,codigo_barras,requiere_receta,laboratorio,categoria')
        .eq('activo', True)
        .order('nombre')
        .execute()
    )
    return list(resp.data or [])


def _list_recientes(db: Any) -> list[dict[str, Any]]:
    """Return up to 10 most-recently-sold distinct products, ordered by latest sale date."""
    # Pull last 50 ventas, get unique producto_ids preserving recency, enrich with product fields
    resp = (
        db.table('ventas')
        .select('producto_id,fecha')
        .not_.is_('producto_id', 'null')
        .order('fecha', desc=True)
        .limit(50)
        .execute()
    )
    seen: set[int] = set()
    ordered_ids: list[int] = []
    for v in (resp.data or []):
        pid = v.get('producto_id')
        if pid is not None and pid not in seen:
            seen.add(pid)
            ordered_ids.append(pid)
            if len(ordered_ids) >= 10:
                break
    if not ordered_ids:
        return []
    prods_resp = (
        db.table('productos')
        .select('id,nombre,precio_venta,stock_actual,codigo_barras')
        .in_('id', ordered_ids)
        .execute()
    )
    by_id = {p['id']: p for p in (prods_resp.data or [])}
    return [by_id[i] for i in ordered_ids if i in by_id]


def _list_obras_sociales(db: Any) -> list[dict[str, Any]]:
    resp = (
        db.table('obras_sociales')
        .select('id,nombre,codigo')
        .eq('activo', True)
        .order('nombre')
        .execute()
    )
    return list(resp.data or [])


def _fetch_page(db: Any, page: int, search: str) -> tuple[list[dict[str, Any]], int]:
    start = (page - 1) * _page_size()
    end = start + _page_size() - 1
    query = db.table('ventas').select('*', count='exact')
    if search:
        like = f'%{search}%'
        query = query.or_(f'farmaceutico.ilike.{like},metodo_pago.ilike.{like},obra_social.ilike.{like}')
    response = query.order('fecha', desc=True).range(start, end).execute()
    items = list(response.data or [])
    total = int(response.count or 0)

    # Enrich with producto nombre
    product_ids = {v.get('producto_id') for v in items if v.get('producto_id') is not None}
    name_map: dict[int, str] = {}
    if product_ids:
        names_resp = db.table('productos').select('id,nombre').in_('id', list(product_ids)).execute()
        name_map = {p['id']: p.get('nombre') or 'Desconocido' for p in (names_resp.data or [])}
    for v in items:
        v['producto_nombre'] = name_map.get(v.get('producto_id'), 'Desconocido')
        v['total'] = (v.get('cantidad') or 0) * (v.get('precio_unitario') or 0)
    return items, total


@bp.route('/')
def list_view() -> str:
    page = max(1, int(request.args.get('page', 1) or 1))
    search = (request.args.get('q') or '').strip()
    try:
        db = get_supabase()
        items, total = _fetch_page(db, page, search)
    except Exception as exc:
        logger.exception('ventas.list failed')
        flash(f'No se pudo cargar el listado de ventas: {exc}', 'danger')
        items, total = [], 0

    total_pages = max(1, (total + _page_size() - 1) // _page_size())
    return render_template(
        'ventas/list.html',
        items=items,
        format_currency=format_currency,
        page=page,
        total_pages=total_pages,
        total=total,
        search=search,
    )


@bp.route('/nuevo', methods=['GET', 'POST'])
def create() -> str:
    db = get_supabase()
    productos = _list_productos(db)
    obras = _list_obras_sociales(db)
    recientes = _list_recientes(db)

    if request.method == 'POST':
        producto_id_raw = (request.form.get('producto_id') or '').strip()
        if not producto_id_raw:
            flash('Debés seleccionar un producto.', 'danger')
            return render_template('ventas/form.html', item=request.form, mode='create', productos=productos, obras=obras, recientes=recientes, metodos=METODOS_PAGO)
        producto_id = int(producto_id_raw)
        cantidad = to_int(request.form.get('cantidad'))
        precio_unitario = to_float(request.form.get('precio_unitario'))

        if cantidad <= 0 or precio_unitario < 0:
            flash('Cantidad debe ser mayor a cero y precio no puede ser negativo.', 'danger')
            return render_template('ventas/form.html', item=request.form, mode='create', productos=productos, obras=obras, recientes=recientes, metodos=METODOS_PAGO)

        obra_social_id_raw = (request.form.get('obra_social_id') or '').strip()
        obra_social_id = int(obra_social_id_raw) if obra_social_id_raw else None
        obra_social_nombre = 'Particular'
        if obra_social_id is not None:
            match = next((o for o in obras if o['id'] == obra_social_id), None)
            if match:
                obra_social_nombre = match.get('nombre') or 'Particular'

        data = {
            'fecha': datetime.now(timezone.utc).isoformat(),
            'producto_id': producto_id,
            'cantidad': cantidad,
            'precio_unitario': precio_unitario,
            'obra_social_id': obra_social_id,
            'obra_social': obra_social_nombre,
            'metodo_pago': (request.form.get('metodo_pago') or 'Efectivo').strip(),
            'estado': 'completada',
            'farmaceutico': (request.form.get('farmaceutico') or '').strip() or None,
        }

        try:
            # Look up current stock + thresholds to detect insufficient-stock and to
            # know which status bucket the product lives in (needed by the webhook helper).
            stock_resp = db.table('productos').select('id,stock_actual,stock_minimo,punto_reorden,nombre').eq('id', producto_id).single().execute()
            producto = stock_resp.data or {}
            current_stock = int(producto.get('stock_actual') or 0)
            if current_stock < cantidad:
                flash(f'Stock insuficiente para {producto.get("nombre")}. Disponible: {current_stock}.', 'danger')
                return render_template('ventas/form.html', item=request.form, mode='create', productos=productos, obras=obras, recientes=recientes, metodos=METODOS_PAGO)

            # NOTE: non-atomic chained update. For a low-traffic internal tool this is acceptable.
            insert_resp = db.table('ventas').insert(data).execute()
            db.table('productos').update({
                'stock_actual': current_stock - cantidad,
                'fecha_ultima_venta': datetime.now(timezone.utc).isoformat(),
            }).eq('id', producto_id).execute()

            # Re-fetch the product to get its post-sale stock state (and any
            # changes to thresholds) so the webhook payload is accurate.
            after_resp = db.table('productos').select('*').eq('id', producto_id).single().execute()
            producto_actualizado = after_resp.data or producto

            flash('Venta registrada correctamente.', 'success')

            # 1) SIEMPRE: notificar la venta a n8n (demo: sin importar estado de stock)
            notify_venta(data, producto_actualizado)

            # 2) Si hubo transición de estado, notificar alerta de stock bajo
            check_and_notify_transition(
                producto_id=producto_id,
                old_stock=current_stock,
                old_minimo=int(producto.get('stock_minimo') or 0),
                old_reorden=int(producto.get('punto_reorden') or 0),
            )

            return redirect(url_for('ventas.list_view'))
        except Exception as exc:
            logger.exception('ventas.create failed')
            flash(f'Error al registrar la venta: {exc}', 'danger')
            return render_template('ventas/form.html', item=request.form, mode='create', productos=productos, obras=obras, recientes=recientes, metodos=METODOS_PAGO)

    return render_template('ventas/form.html', item={}, mode='create', productos=productos, obras=obras, recientes=recientes, metodos=METODOS_PAGO)


@bp.route('/<int:venta_id>')
def detail(venta_id: int) -> str:
    db = get_supabase()
    try:
        resp = db.table('ventas').select('*').eq('id', venta_id).single().execute()
        item = resp.data
        if not item:
            abort(404)
        producto = None
        if item.get('producto_id'):
            pr = db.table('productos').select('id,nombre').eq('id', item['producto_id']).single().execute()
            producto = pr.data
        item['total'] = (item.get('cantidad') or 0) * (item.get('precio_unitario') or 0)
    except Exception as exc:
        logger.exception('ventas.detail failed')
        flash(f'Error al cargar venta: {exc}', 'danger')
        return redirect(url_for('ventas.list_view'))
    return render_template('ventas/detail.html', item=item, producto=producto)


@bp.route('/<int:venta_id>/editar', methods=['GET', 'POST'])
def update(venta_id: int) -> str:
    db = get_supabase()
    if request.method == 'GET':
        resp = db.table('ventas').select('*').eq('id', venta_id).single().execute()
        item = resp.data
        if not item:
            abort(404)
        return render_template(
            'ventas/form.html',
            item=item,
            mode='edit',
            venta_id=venta_id,
            productos=_list_productos(db),
            obras=_list_obras_sociales(db),
            metodos=METODOS_PAGO,
        )

    data = {
        'cantidad': to_int(request.form.get('cantidad')),
        'precio_unitario': to_float(request.form.get('precio_unitario')),
        'metodo_pago': (request.form.get('metodo_pago') or 'Efectivo').strip(),
        'estado': (request.form.get('estado') or 'completada').strip(),
        'farmaceutico': (request.form.get('farmaceutico') or '').strip() or None,
    }
    try:
        db.table('ventas').update(data).eq('id', venta_id).execute()
        flash('Venta actualizada.', 'success')
        return redirect(url_for('ventas.detail', venta_id=venta_id))
    except Exception as exc:
        logger.exception('ventas.update failed')
        flash(f'Error al actualizar venta: {exc}', 'danger')
        return render_template(
            'ventas/form.html',
            item=request.form,
            mode='edit',
            venta_id=venta_id,
            productos=_list_productos(db),
            obras=_list_obras_sociales(db),
            metodos=METODOS_PAGO,
        )


@bp.route('/<int:venta_id>/eliminar', methods=['POST'])
def delete(venta_id: int) -> str:
    db = get_supabase()
    try:
        # Fetch the venta first so we know producto_id and cantidad to restore
        venta_resp = db.table('ventas').select('producto_id,cantidad').eq('id', venta_id).single().execute()
        venta = venta_resp.data or {}
        producto_id = venta.get('producto_id')
        cantidad = int(venta.get('cantidad') or 0)

        # Fetch product's OLD stock + thresholds BEFORE the sale is removed
        old_stock = 0
        old_minimo = 0
        old_reorden = 0
        if producto_id is not None:
            prod_resp = db.table('productos').select('stock_actual,stock_minimo,punto_reorden').eq('id', producto_id).single().execute()
            prod = prod_resp.data or {}
            old_stock = int(prod.get('stock_actual') or 0)
            old_minimo = int(prod.get('stock_minimo') or 0)
            old_reorden = int(prod.get('punto_reorden') or 0)

        # Delete the venta, then restore stock
        db.table('ventas').delete().eq('id', venta_id).execute()
        if producto_id is not None and cantidad > 0:
            adjust_stock(producto_id, +cantidad)
            # Notify transition (e.g. RECUPERADO if stock goes back to OK)
            check_and_notify_transition(
                producto_id=producto_id,
                old_stock=old_stock,
                old_minimo=old_minimo,
                old_reorden=old_reorden,
            )

        flash('Venta eliminada y stock restaurado.', 'success')
    except Exception as exc:
        logger.exception('ventas.delete failed')
        flash(f'Error al eliminar venta: {exc}', 'danger')
    return redirect(url_for('ventas.list_view'))