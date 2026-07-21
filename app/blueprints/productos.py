"""Productos blueprint — CRUD + stock status + n8n webhook on transitions."""
from __future__ import annotations

import logging
from typing import Any

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from db import get_supabase
from app.utils import (
    PAGE_SIZE_DEFAULT,
    stock_status,
    stock_badge,
    to_bool,
    to_float,
    to_int,
)
from app.services.stock import check_and_notify_transition

bp = Blueprint('productos', __name__)
logger = logging.getLogger(__name__)


def _page_size() -> int:
    return PAGE_SIZE_DEFAULT


def _parse_form(form: Any) -> dict[str, Any]:
    proveedor_raw = (form.get('proveedor_id') or '').strip()
    return {
        'nombre': (form.get('nombre') or '').strip(),
        'descripcion': (form.get('descripcion') or '').strip() or None,
        'codigo_barras': (form.get('codigo_barras') or '').strip() or None,
        'principio_activo': (form.get('principio_activo') or '').strip() or None,
        'laboratorio': (form.get('laboratorio') or '').strip() or None,
        'presentacion': (form.get('presentacion') or '').strip() or None,
        'categoria': (form.get('categoria') or '').strip() or None,
        'requiere_receta': to_bool(form.get('requiere_receta')),
        'stock_actual': to_int(form.get('stock_actual')),
        'stock_minimo': to_int(form.get('stock_minimo')),
        'punto_reorden': to_int(form.get('punto_reorden')),
        'precio_compra': to_float(form.get('precio_compra')),
        'precio_venta': to_float(form.get('precio_venta')),
        'proveedor_id': int(proveedor_raw) if proveedor_raw else None,
        'activo': to_bool(form.get('activo'), default=True),
    }


def _list_proveedores(db: Any) -> list[dict[str, Any]]:
    resp = db.table('proveedores').select('id,nombre').eq('activo', True).order('nombre').execute()
    return list(resp.data or [])


def _fetch_page(db: Any, page: int, search: str, status_filter: str) -> tuple[list[dict[str, Any]], int]:
    start = (page - 1) * _page_size()
    end = start + _page_size() - 1
    query = db.table('productos').select('*', count='exact')
    if search:
        like = f'%{search}%'
        query = query.or_(
            f'nombre.ilike.{like},codigo_barras.ilike.{like},principio_activo.ilike.{like},laboratorio.ilike.{like}'
        )
    response = query.order('nombre').range(start, end).execute()
    items = list(response.data or [])
    total = int(response.count or 0)

    if status_filter and status_filter != 'TODOS':
        items = [
            p for p in items
            if stock_status(p.get('stock_actual') or 0, p.get('stock_minimo') or 0, p.get('punto_reorden') or 0)
            == status_filter
        ]
    return items, total


@bp.route('/')
def list_view() -> str:
    page = max(1, int(request.args.get('page', 1) or 1))
    search = (request.args.get('q') or '').strip()
    status_filter = (request.args.get('status') or 'TODOS').upper()
    try:
        db = get_supabase()
        items, total = _fetch_page(db, page, search, status_filter)
    except Exception as exc:
        logger.exception('productos.list failed')
        flash(f'No se pudo cargar el listado de productos: {exc}', 'danger')
        items, total = [], 0

    decorated = [
        {**p, 'status': stock_status(p.get('stock_actual') or 0, p.get('stock_minimo') or 0, p.get('punto_reorden') or 0)}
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
    db = get_supabase()
    if request.method == 'POST':
        try:
            data = _parse_form(request.form)
        except (TypeError, ValueError) as exc:
            logger.warning('productos.create: bad form data: %s', exc)
            flash(f'Datos del formulario inválidos: {exc}', 'danger')
            return render_template('productos/form.html', item={}, mode='create', proveedores=[])

        if not data.get('nombre'):
            flash('El nombre es obligatorio.', 'danger')
            return render_template('productos/form.html', item=data, mode='create', proveedores=[])

        # Best-effort proveedores list for the re-render below
        proveedores_list: list[dict[str, Any]] = []
        try:
            proveedores_list = _list_proveedores(db)
        except Exception as exc:
            logger.warning('productos.create: failed to fetch proveedores for re-render: %s', exc)

        try:
            db.table('productos').insert(data).execute()
            flash('Producto creado correctamente.', 'success')
            return redirect(url_for('productos.list_view'))
        except Exception as exc:
            logger.exception('productos.create failed')
            flash(f'Error al crear producto: {exc}', 'danger')
            return render_template(
                'productos/form.html',
                item=data,
                mode='create',
                proveedores=proveedores_list,
            )

    # GET
    proveedores_list: list[dict[str, Any]] = []
    try:
        proveedores_list = _list_proveedores(db)
    except Exception as exc:
        logger.warning('productos.create (GET): failed to fetch proveedores: %s', exc)
        flash(f'No se pudo cargar el listado de proveedores: {exc}', 'warning')
    return render_template('productos/form.html', item={}, mode='create', proveedores=proveedores_list)


@bp.route('/<int:producto_id>')
def detail(producto_id: int) -> str:
    db = get_supabase()
    try:
        resp = db.table('productos').select('*').eq('id', producto_id).single().execute()
        item = resp.data
        if not item:
            abort(404)
        proveedor = None
        if item.get('proveedor_id'):
            pr = db.table('proveedores').select('id,nombre').eq('id', item['proveedor_id']).single().execute()
            proveedor = pr.data
    except Exception as exc:
        logger.exception('productos.detail failed')
        flash(f'Error al cargar producto: {exc}', 'danger')
        return redirect(url_for('productos.list_view'))

    item['status'] = stock_status(item.get('stock_actual') or 0, item.get('stock_minimo') or 0, item.get('punto_reorden') or 0)
    return render_template('productos/detail.html', item=item, proveedor=proveedor)


@bp.route('/<int:producto_id>/editar', methods=['GET', 'POST'])
def update(producto_id: int) -> str:
    db = get_supabase()
    if request.method == 'GET':
        resp = db.table('productos').select('*').eq('id', producto_id).single().execute()
        item = resp.data
        if not item:
            abort(404)
        return render_template(
            'productos/form.html', item=item, mode='edit', producto_id=producto_id, proveedores=_list_proveedores(db)
        )

    # Snapshot previous values to detect stock-status transitions
    try:
        old_resp = db.table('productos').select('*').eq('id', producto_id).single().execute()
        old = old_resp.data or {}
    except Exception as exc:
        logger.exception('productos.update old snapshot failed')
        old = {}

    data = _parse_form(request.form)
    if not data['nombre']:
        flash('El nombre es obligatorio.', 'danger')
        return render_template(
            'productos/form.html', item=data, mode='edit', producto_id=producto_id, proveedores=_list_proveedores(db)
        )

    try:
        db.table('productos').update(data).eq('id', producto_id).execute()
    except Exception as exc:
        logger.exception('productos.update failed')
        flash(f'Error al actualizar producto: {exc}', 'danger')
        return render_template(
            'productos/form.html', item=data, mode='edit', producto_id=producto_id, proveedores=_list_proveedores(db)
        )

    # Webhook transition (centralized)
    check_and_notify_transition(
        producto_id=producto_id,
        old_stock=int(old.get('stock_actual') or 0),
        old_minimo=int(old.get('stock_minimo') or 0),
        old_reorden=int(old.get('punto_reorden') or 0),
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