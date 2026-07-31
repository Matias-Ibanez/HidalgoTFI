"""Ventas blueprint — CRUD + chained stock decrement on insert."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from flask import Blueprint, flash, g, redirect, render_template, request, url_for

from app.auth import login_required
from app.errors import fetch_or_404, safe_single
from app.services.stock import adjust_stock, check_and_notify_transition, notify_venta
from app.utils import PAGE_SIZE_DEFAULT, format_currency, to_float, to_int
from db import get_supabase

bp = Blueprint('ventas', __name__)
logger = logging.getLogger(__name__)

METODOS_PAGO = ['Efectivo', 'Tarjeta', 'Transferencia']


def _page_size() -> int:
    return PAGE_SIZE_DEFAULT


def _safe_list(callable_, *args, **kwargs) -> list[dict[str, Any]]:
    """Run a Supabase list helper, swallowing connection errors with a log."""
    try:
        return list(callable_(*args, **kwargs) or [])
    except Exception as exc:
        logger.warning('ventas list helper failed: %s', exc)
        return []


def _list_productos(db: Any) -> list[dict[str, Any]]:
    try:
        resp = (
            db.table('productos')
            .select(
                'id,nombre,precio_venta,stock_actual,stock_minimo,punto_reorden,codigo_barras,requiere_receta,laboratorio,categoria'
            )
            .eq('activo', True)
            .order('nombre')
            .execute()
        )
    except Exception as exc:
        logger.warning('ventas._list_productos failed: %s', exc)
        return []
    return list(resp.data or [])


def _list_recientes(db: Any) -> list[dict[str, Any]]:
    """Return up to 10 most-recently-sold distinct products, ordered by latest sale date."""
    try:
        resp = (
            db.table('ventas')
            .select('producto_id,fecha')
            .not_.is_('producto_id', 'null')
            .order('fecha', desc=True)
            .limit(50)
            .execute()
        )
    except Exception as exc:
        logger.warning('ventas._list_recientes failed: %s', exc)
        return []
    seen: set[int] = set()
    ordered_ids: list[int] = []
    for v in resp.data or []:
        pid = v.get('producto_id')
        if pid is not None and pid not in seen:
            seen.add(pid)
            ordered_ids.append(pid)
            if len(ordered_ids) >= 10:
                break
    if not ordered_ids:
        return []
    try:
        prods_resp = (
            db.table('productos')
            .select('id,nombre,precio_venta,stock_actual,codigo_barras')
            .in_('id', ordered_ids)
            .execute()
        )
    except Exception as exc:
        logger.warning('ventas._list_recientes (products) failed: %s', exc)
        return []
    by_id = {p['id']: p for p in (prods_resp.data or [])}
    return [by_id[i] for i in ordered_ids if i in by_id]


def _list_obras_sociales(db: Any) -> list[dict[str, Any]]:
    try:
        resp = (
            db.table('obras_sociales').select('id,nombre,codigo').eq('activo', True).order('nombre').execute()
        )
    except Exception as exc:
        logger.warning('ventas._list_obras_sociales failed: %s', exc)
        return []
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

    product_ids = {v.get('producto_id') for v in items if v.get('producto_id') is not None}
    name_map: dict[int, str] = {}
    if product_ids:
        try:
            names_resp = db.table('productos').select('id,nombre').in_('id', list(product_ids)).execute()
            name_map = {p['id']: p.get('nombre') or 'Desconocido' for p in (names_resp.data or [])}
        except Exception as exc:
            logger.warning('ventas._fetch_page (product names) failed: %s', exc)
    for v in items:
        v['producto_nombre'] = name_map.get(v.get('producto_id'), 'Desconocido')
        v['total'] = (v.get('cantidad') or 0) * (v.get('precio_unitario') or 0)
    return items, total


def _recover_form(form: Any) -> dict[str, Any]:
    """Cast ImmutableMultiDict back to a dict that templates can render."""
    return {key: form.get(key) for key in form}


def _resolve_farmaceutico(form_value: str | None) -> str | None:
    """Prefer the form input (so a senior can register a sale for someone else),
    otherwise default to the active operator from the session."""
    raw = (form_value or '').strip()
    return raw or g.get('current_user')


@bp.route('/')
def list_view() -> str:
    page = max(1, int(request.args.get('page', 1) or 1))
    search = (request.args.get('q') or '').strip()
    items: list[dict[str, Any]] = []
    total = 0
    try:
        db = get_supabase()
        items, total = _fetch_page(db, page, search)
    except Exception as exc:
        logger.exception('ventas.list failed')
        flash(f'No se pudo cargar el listado de ventas: {exc}', 'danger')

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


@bp.route('/mias')
@login_required
def mias() -> str:
    """Show the active operator's most recent sales."""
    page = max(1, int(request.args.get('page', 1) or 1))
    user = g.current_user
    items: list[dict[str, Any]] = []
    total = 0
    try:
        db = get_supabase()
        start = (page - 1) * _page_size()
        end = start + _page_size() - 1
        resp = (
            db.table('ventas')
            .select('*', count='exact')
            .eq('farmaceutico', user)
            .order('fecha', desc=True)
            .range(start, end)
            .execute()
        )
        items = list(resp.data or [])
        total = int(resp.count or 0)
        product_ids = {v.get('producto_id') for v in items if v.get('producto_id') is not None}
        name_map: dict[int, str] = {}
        if product_ids:
            try:
                names_resp = db.table('productos').select('id,nombre').in_('id', list(product_ids)).execute()
                name_map = {p['id']: p.get('nombre') or 'Desconocido' for p in (names_resp.data or [])}
            except Exception as exc:
                logger.warning('ventas.mias (product names) failed: %s', exc)
        for v in items:
            v['producto_nombre'] = name_map.get(v.get('producto_id'), 'Desconocido')
            v['total'] = (v.get('cantidad') or 0) * (v.get('precio_unitario') or 0)
    except Exception as exc:
        logger.exception('ventas.mias failed')
        flash(f'No se pudieron cargar tus ventas: {exc}', 'danger')

    total_pages = max(1, (total + _page_size() - 1) // _page_size())
    return render_template(
        'ventas/mias.html',
        items=items,
        page=page,
        total_pages=total_pages,
        total=total,
        farmaceutico=user,
    )


@bp.route('/nuevo', methods=['GET', 'POST'])
@login_required
def create() -> str:
    try:
        db = get_supabase()
    except Exception as exc:
        logger.warning('ventas.create: get_supabase failed: %s', exc)
        flash('No se pudo conectar con la base de datos. Verificá la configuración.', 'danger')
        return render_template(
            'ventas/form.html',
            item={'farmaceutico': g.get('current_user') or ''},
            mode='create',
            productos=[],
            obras=[],
            recientes=[],
            metodos=METODOS_PAGO,
            errors={},
        )

    productos = _list_productos(db)
    obras = _list_obras_sociales(db)
    recientes = _list_recientes(db)

    if request.method == 'POST':
        producto_id_raw = (request.form.get('producto_id') or '').strip()
        form_state = _recover_form(request.form)
        # Pre-fill farmaceutico from session if missing
        if not (form_state.get('farmaceutico') or '').strip():
            form_state['farmaceutico'] = g.get('current_user') or ''
        errors: dict[str, str] = {}

        if not producto_id_raw:
            errors['producto_id'] = 'Tenés que seleccionar un producto.'
        producto_id: int | None = None
        if producto_id_raw:
            try:
                producto_id = int(producto_id_raw)
            except ValueError:
                errors['producto_id'] = 'Producto inválido.'

        cantidad = to_int(request.form.get('cantidad'))
        precio_unitario = to_float(request.form.get('precio_unitario'))

        if cantidad <= 0:
            errors['cantidad'] = 'La cantidad debe ser mayor a cero.'
        if precio_unitario < 0:
            errors['precio_unitario'] = 'El precio no puede ser negativo.'

        if errors:
            for msg in errors.values():
                flash(msg, 'danger')
            return render_template(
                'ventas/form.html',
                item=form_state,
                mode='create',
                productos=productos,
                obras=obras,
                recientes=recientes,
                metodos=METODOS_PAGO,
                errors=errors,
            )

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
            'farmaceutico': _resolve_farmaceutico(request.form.get('farmaceutico')),
        }

        producto = (
            safe_single('productos', producto_id, select='id,stock_actual,stock_minimo,punto_reorden,nombre')
            or {}
        )
        current_stock = int(producto.get('stock_actual') or 0)
        if current_stock < cantidad:
            flash(
                f'Stock insuficiente para {producto.get("nombre") or "el producto seleccionado"}. '
                f'Disponible: {current_stock}, intentaste vender: {cantidad}.',
                'danger',
            )
            errors['cantidad'] = 'Stock insuficiente.'
            return render_template(
                'ventas/form.html',
                item=form_state,
                mode='create',
                productos=productos,
                obras=obras,
                recientes=recientes,
                metodos=METODOS_PAGO,
                errors=errors,
            )

        try:
            db.table('ventas').insert(data).execute()
            db.table('productos').update(
                {
                    'stock_actual': max(0, current_stock - cantidad),
                    'fecha_ultima_venta': datetime.now(timezone.utc).isoformat(),
                }
            ).eq('id', producto_id).execute()

            producto_actualizado = safe_single('productos', producto_id) or producto

            flash('Venta registrada correctamente.', 'success')

            # Only fire the VENTA webhook here. The stock-transition webhook
            # (notify_stock_critico via check_and_notify_transition) is
            # intentionally NOT triggered on ventas.create, because
            # notify_venta's payload already carries the resulting stock
            # status and the receiver (n8n) would otherwise send a duplicate
            # Telegram message per sale.
            notify_venta(data, producto_actualizado)

            return redirect(url_for('ventas.list_view'))
        except Exception as exc:
            logger.exception('ventas.create failed')
            flash(f'Error al registrar la venta: {exc}', 'danger')
            return render_template(
                'ventas/form.html',
                item=form_state,
                mode='create',
                productos=productos,
                obras=obras,
                recientes=recientes,
                metodos=METODOS_PAGO,
                errors=errors,
            )

    return render_template(
        'ventas/form.html',
        item={'farmaceutico': g.get('current_user') or ''},
        mode='create',
        productos=productos,
        obras=obras,
        recientes=recientes,
        metodos=METODOS_PAGO,
        errors={},
    )


@bp.route('/<int:venta_id>')
def detail(venta_id: int) -> str:
    try:
        item = fetch_or_404('ventas', venta_id)
        producto = None
        if item.get('producto_id'):
            producto = safe_single('productos', item['producto_id'], select='id,nombre')
        item['total'] = (item.get('cantidad') or 0) * (item.get('precio_unitario') or 0)
    except Exception as exc:
        logger.exception('ventas.detail failed')
        flash(f'Error al cargar venta: {exc}', 'danger')
        return redirect(url_for('ventas.list_view'))
    return render_template('ventas/detail.html', item=item, producto=producto)


@bp.route('/<int:venta_id>/editar', methods=['GET', 'POST'])
@login_required
def update(venta_id: int) -> str:
    try:
        db = get_supabase()
        item = fetch_or_404('ventas', venta_id)
    except Exception as exc:
        logger.exception('ventas.update failed to load')
        flash(f'Error al cargar la venta: {exc}', 'danger')
        return redirect(url_for('ventas.list_view'))

    if request.method == 'GET':
        return render_template(
            'ventas/form.html',
            item=item,
            mode='edit',
            venta_id=venta_id,
            productos=_list_productos(db),
            obras=_list_obras_sociales(db),
            metodos=METODOS_PAGO,
            errors={},
        )

    cantidad = to_int(request.form.get('cantidad'))
    precio_unitario = to_float(request.form.get('precio_unitario'))
    errors: dict[str, str] = {}
    if cantidad <= 0:
        errors['cantidad'] = 'La cantidad debe ser mayor a cero.'
    if precio_unitario < 0:
        errors['precio_unitario'] = 'El precio no puede ser negativo.'

    data = {
        'cantidad': cantidad,
        'precio_unitario': precio_unitario,
        'metodo_pago': (request.form.get('metodo_pago') or 'Efectivo').strip(),
        'estado': (request.form.get('estado') or 'completada').strip(),
        'farmaceutico': _resolve_farmaceutico(request.form.get('farmaceutico')),
    }
    if errors:
        for msg in errors.values():
            flash(msg, 'danger')
        return render_template(
            'ventas/form.html',
            item={**item, **request.form},
            mode='edit',
            venta_id=venta_id,
            productos=_list_productos(db),
            obras=_list_obras_sociales(db),
            metodos=METODOS_PAGO,
            errors=errors,
        )
    try:
        db.table('ventas').update(data).eq('id', venta_id).execute()
        flash('Venta actualizada.', 'success')
        return redirect(url_for('ventas.detail', venta_id=venta_id))
    except Exception as exc:
        logger.exception('ventas.update failed')
        flash(f'Error al actualizar venta: {exc}', 'danger')
        return render_template(
            'ventas/form.html',
            item={**item, **request.form},
            mode='edit',
            venta_id=venta_id,
            productos=_list_productos(db),
            obras=_list_obras_sociales(db),
            metodos=METODOS_PAGO,
            errors=errors,
        )


@bp.route('/<int:venta_id>/eliminar', methods=['POST'])
@login_required
def delete(venta_id: int) -> str:
    db = get_supabase()
    try:
        venta = safe_single('ventas', venta_id, select='producto_id,cantidad') or {}
        producto_id = venta.get('producto_id')
        cantidad = int(venta.get('cantidad') or 0)

        old_stock = 0
        old_minimo = 0
        old_reorden = 0
        if producto_id is not None:
            prod = (
                safe_single('productos', producto_id, select='stock_actual,stock_minimo,punto_reorden') or {}
            )
            old_stock = int(prod.get('stock_actual') or 0)
            old_minimo = int(prod.get('stock_minimo') or 0)
            old_reorden = int(prod.get('punto_reorden') or 0)

        db.table('ventas').delete().eq('id', venta_id).execute()
        if producto_id is not None and cantidad > 0:
            adjust_stock(producto_id, +cantidad)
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
