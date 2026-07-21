"""Productos blueprint — CRUD + stock status + n8n webhook on transitions."""

from __future__ import annotations

import logging
from typing import Any

from flask import Blueprint, flash, redirect, render_template, request, url_for

from app.errors import fetch_or_404, safe_single
from app.services.stock import check_and_notify_transition
from app.utils import (
    PAGE_SIZE_DEFAULT,
    stock_badge,
    stock_status,
    to_bool,
    to_float,
    to_int,
)
from db import get_supabase

bp = Blueprint('productos', __name__)
logger = logging.getLogger(__name__)


def _page_size() -> int:
    return PAGE_SIZE_DEFAULT


def _parse_form(form: Any) -> dict[str, Any]:
    """Convert raw form input into the dict we send to Supabase.

    Returns a ``(data, errors)`` tuple so the view can render field-level
    errors instead of crashing with ``ValueError`` on bad numeric input.
    """
    errors: dict[str, str] = {}

    nombre = (form.get('nombre') or '').strip()
    if not nombre:
        errors['nombre'] = 'El nombre es obligatorio.'

    proveedor_raw = (form.get('proveedor_id') or '').strip()
    proveedor_id: int | None
    if proveedor_raw:
        try:
            proveedor_id = int(proveedor_raw)
        except ValueError:
            errors['proveedor_id'] = 'Proveedor inválido.'
            proveedor_id = None
    else:
        proveedor_id = None

    stock_actual = to_int(form.get('stock_actual'))
    stock_minimo = to_int(form.get('stock_minimo'))
    punto_reorden = to_int(form.get('punto_reorden'))
    if stock_actual < 0 or stock_minimo < 0 or punto_reorden < 0:
        errors['stock_actual'] = 'Los valores de stock no pueden ser negativos.'

    precio_compra = to_float(form.get('precio_compra'))
    precio_venta = to_float(form.get('precio_venta'))
    if precio_compra < 0 or precio_venta < 0:
        errors['precio_compra'] = 'Los precios no pueden ser negativos.'
    if precio_venta and precio_compra and precio_venta < precio_compra:
        errors['precio_venta'] = 'El precio de venta es menor al de compra.'

    data: dict[str, Any] = {
        'nombre': nombre,
        'descripcion': (form.get('descripcion') or '').strip() or None,
        'codigo_barras': (form.get('codigo_barras') or '').strip() or None,
        'principio_activo': (form.get('principio_activo') or '').strip() or None,
        'laboratorio': (form.get('laboratorio') or '').strip() or None,
        'presentacion': (form.get('presentacion') or '').strip() or None,
        'categoria': (form.get('categoria') or '').strip() or None,
        'requiere_receta': to_bool(form.get('requiere_receta')),
        'stock_actual': stock_actual,
        'stock_minimo': stock_minimo,
        'punto_reorden': punto_reorden,
        'precio_compra': precio_compra,
        'precio_venta': precio_venta,
        'proveedor_id': proveedor_id,
        'activo': to_bool(form.get('activo'), default=True),
    }
    return data, errors


def _list_proveedores(db: Any) -> list[dict[str, Any]]:
    try:
        resp = db.table('proveedores').select('id,nombre').eq('activo', True).order('nombre').execute()
    except Exception as exc:
        logger.warning('productos: failed to fetch proveedores: %s', exc)
        return []
    return list(resp.data or [])


def _fetch_page(db: Any, page: int, search: str, status_filter: str) -> tuple[list[dict[str, Any]], int]:
    """Return the items for the current page plus the unfiltered total.

    We paginate against the unfiltered (or text-search-filtered) result set,
    then apply the status filter client-side — that lets the user know how
    many rows match overall without us needing a server-side stored proc.
    """
    page_size = _page_size()
    start = (page - 1) * page_size
    end = start + page_size - 1
    query = db.table('productos').select('*', count='exact')
    if search:
        like = f'%{search}%'
        query = query.or_(
            f'nombre.ilike.{like},codigo_barras.ilike.{like},principio_activo.ilike.{like},laboratorio.ilike.{like}'
        )
    response = query.order('nombre').range(start, end).execute()
    items = list(response.data or [])
    total = int(response.count or 0)
    return items, total


def _apply_status_filter(items: list[dict[str, Any]], status_filter: str) -> list[dict[str, Any]]:
    if not status_filter or status_filter == 'TODOS':
        return items
    return [
        p
        for p in items
        if stock_status(p.get('stock_actual') or 0, p.get('stock_minimo') or 0, p.get('punto_reorden') or 0)
        == status_filter
    ]


def _form_context(
    data: dict[str, Any], errors: dict[str, str], proveedores: list[dict[str, Any]]
) -> dict[str, Any]:
    """Attach per-field errors to a copy of the form data for rendering."""
    item = dict(data)
    item['_errors'] = errors
    return {
        'item': item,
        'mode': 'create',
        'proveedores': proveedores,
        'errors': errors,
    }


@bp.route('/')
def list_view() -> str:
    page = max(1, int(request.args.get('page', 1) or 1))
    search = (request.args.get('q') or '').strip()
    status_filter = (request.args.get('status') or 'TODOS').upper()
    items: list[dict[str, Any]] = []
    total = 0
    try:
        db = get_supabase()
        raw_items, total = _fetch_page(db, page, search, status_filter)
        items = _apply_status_filter(raw_items, status_filter)
    except Exception as exc:
        logger.exception('productos.list failed')
        flash(f'No se pudo cargar el listado de productos: {exc}', 'danger')

    decorated = [
        {
            **p,
            'status': stock_status(
                p.get('stock_actual') or 0, p.get('stock_minimo') or 0, p.get('punto_reorden') or 0
            ),
        }
        for p in items
    ]
    total_pages = max(1, (total + _page_size() - 1) // _page_size())
    return render_template(
        'productos/list.html',
        items=decorated,
        stock_badge=stock_badge,
        page=page,
        total_pages=total_pages,
        total=total,
        search=search,
        status_filter=status_filter,
    )


@bp.route('/nuevo', methods=['GET', 'POST'])
def create() -> str:
    proveedores_list: list[dict[str, Any]] = []
    db = None
    try:
        db = get_supabase()
        proveedores_list = _list_proveedores(db)
    except Exception as exc:
        logger.warning('productos.create: get_supabase failed: %s', exc)
        flash('No se pudo conectar con la base de datos. Verificá la configuración.', 'danger')
        return render_template('productos/form.html', item={}, mode='create', proveedores=[], errors={})

    if request.method == 'POST':
        data, errors = _parse_form(request.form)
        if errors:
            for msg in errors.values():
                flash(msg, 'danger')
            return render_template(
                'productos/form.html',
                item=data,
                mode='create',
                proveedores=proveedores_list,
                errors=errors,
            )

        try:
            db.table('productos').insert(data).execute()
            flash('Producto creado correctamente.', 'success')
            return redirect(url_for('productos.list_view'))
        except Exception as exc:
            logger.exception('productos.create failed')
            friendly = _friendly_supabase_error(exc, 'crear el producto')
            flash(friendly, 'danger')
            return render_template(
                'productos/form.html',
                item=data,
                mode='create',
                proveedores=proveedores_list,
                errors=errors,
            )

    return render_template(
        'productos/form.html',
        item={},
        mode='create',
        proveedores=proveedores_list,
        errors={},
    )


@bp.route('/<int:producto_id>')
def detail(producto_id: int) -> str:
    try:
        item = fetch_or_404('productos', producto_id)
        proveedor = None
        if item.get('proveedor_id'):
            proveedor = safe_single('proveedores', item['proveedor_id'], select='id,nombre')
    except Exception as exc:
        logger.exception('productos.detail failed')
        flash(f'Error al cargar producto: {exc}', 'danger')
        return redirect(url_for('productos.list_view'))

    item['status'] = stock_status(
        item.get('stock_actual') or 0, item.get('stock_minimo') or 0, item.get('punto_reorden') or 0
    )
    return render_template('productos/detail.html', item=item, proveedor=proveedor)


@bp.route('/<int:producto_id>/editar', methods=['GET', 'POST'])
def update(producto_id: int) -> str:
    try:
        db = get_supabase()
        item = fetch_or_404('productos', producto_id)
        proveedores_list = _list_proveedores(db)
    except Exception as exc:
        logger.exception('productos.update failed to load')
        flash(f'Error al cargar el producto: {exc}', 'danger')
        return redirect(url_for('productos.list_view'))

    if request.method == 'GET':
        item['_errors'] = {}
        return render_template(
            'productos/form.html',
            item=item,
            mode='edit',
            producto_id=producto_id,
            proveedores=proveedores_list,
            errors={},
        )

    old_stock = int(item.get('stock_actual') or 0)
    old_minimo = int(item.get('stock_minimo') or 0)
    old_reorden = int(item.get('punto_reorden') or 0)

    data, errors = _parse_form(request.form)
    if errors:
        for msg in errors.values():
            flash(msg, 'danger')
        data['_errors'] = errors
        return render_template(
            'productos/form.html',
            item=data,
            mode='edit',
            producto_id=producto_id,
            proveedores=proveedores_list,
            errors=errors,
        )

    try:
        db.table('productos').update(data).eq('id', producto_id).execute()
    except Exception as exc:
        logger.exception('productos.update failed')
        flash(_friendly_supabase_error(exc, 'actualizar el producto'), 'danger')
        data['_errors'] = errors
        return render_template(
            'productos/form.html',
            item=data,
            mode='edit',
            producto_id=producto_id,
            proveedores=proveedores_list,
            errors=errors,
        )

    # Webhook transition (centralized, best-effort, never raises)
    check_and_notify_transition(
        producto_id=producto_id,
        old_stock=old_stock,
        old_minimo=old_minimo,
        old_reorden=old_reorden,
    )

    flash('Producto actualizado.', 'success')
    return redirect(url_for('productos.detail', producto_id=producto_id))


@bp.route('/<int:producto_id>/eliminar', methods=['POST'])
def delete(producto_id: int) -> str:
    try:
        get_supabase().table('productos').delete().eq('id', producto_id).execute()
        flash('Producto eliminado.', 'success')
    except Exception as exc:
        logger.exception('productos.delete failed')
        flash(f'Error al eliminar producto: {exc}', 'danger')
    return redirect(url_for('productos.list_view'))


def _friendly_supabase_error(exc: Exception, action: str) -> str:
    """Map common Supabase/PostgREST errors to a Spanish message."""
    msg = str(exc)
    lowered = msg.lower()
    if 'foreign key' in lowered:
        return 'Hay datos relacionados que impiden esta acción. Verificá proveedor y dependencias.'
    if 'duplicate key' in lowered or 'unique' in lowered:
        return 'Ya existe un registro con esos datos únicos (código de barras).'
    if 'check constraint' in lowered or 'null value' in lowered:
        return 'Faltan datos obligatorios o no cumplen las reglas de la base.'
    return f'No se pudo {action}: {msg}'
