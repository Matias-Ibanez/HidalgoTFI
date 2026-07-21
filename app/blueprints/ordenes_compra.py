"""Órdenes de compra blueprint — CRUD + marcar_recibida / cancelar actions."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from flask import Blueprint, flash, redirect, render_template, request, url_for

from app.errors import fetch_or_404, safe_single
from app.utils import PAGE_SIZE_DEFAULT, to_float
from db import get_supabase

bp = Blueprint('ordenes_compra', __name__)
logger = logging.getLogger(__name__)

ESTADOS = ['enviada', 'recibida', 'cancelada']


def _page_size() -> int:
    return PAGE_SIZE_DEFAULT


def _list_proveedores(db: Any) -> list[dict[str, Any]]:
    try:
        resp = db.table('proveedores').select('id,nombre').order('nombre').execute()
    except Exception as exc:
        logger.warning('ordenes_compra._list_proveedores failed: %s', exc)
        return []
    return list(resp.data or [])


def _fetch_page(db: Any, page: int, search: str) -> tuple[list[dict[str, Any]], int]:
    start = (page - 1) * _page_size()
    end = start + _page_size() - 1
    query = db.table('ordenes_compra').select('*', count='exact')
    if search:
        like = f'%{search}%'
        query = query.or_(f'numero_remito.ilike.{like},estado.ilike.{like},notas.ilike.{like}')
    response = query.order('fecha_orden', desc=True).range(start, end).execute()
    items = list(response.data or [])
    total = int(response.count or 0)

    proveedor_ids = {o.get('proveedor_id') for o in items if o.get('proveedor_id') is not None}
    if proveedor_ids:
        try:
            prov_resp = db.table('proveedores').select('id,nombre').in_('id', list(proveedor_ids)).execute()
            name_map = {p['id']: p.get('nombre') or 'Desconocido' for p in (prov_resp.data or [])}
        except Exception as exc:
            logger.warning('ordenes_compra._fetch_page (prov names) failed: %s', exc)
            name_map = {}
        for o in items:
            o['proveedor_nombre'] = name_map.get(o.get('proveedor_id'), 'Desconocido')
    return items, total


def _parse_form(form: Any) -> tuple[dict[str, Any], dict[str, str]]:
    errors: dict[str, str] = {}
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

    fecha_orden_raw = (form.get('fecha_orden') or '').strip()
    monto_estimado = to_float(form.get('monto_estimado'))
    if monto_estimado < 0:
        errors['monto_estimado'] = 'El monto estimado no puede ser negativo.'

    monto_real_raw = (form.get('monto_real') or '').strip()
    monto_real = to_float(monto_real_raw) if monto_real_raw else None
    if monto_real is not None and monto_real < 0:
        errors['monto_real'] = 'El monto real no puede ser negativo.'

    data = {
        'proveedor_id': proveedor_id,
        'fecha_orden': fecha_orden_raw or datetime.now(timezone.utc).isoformat(),
        'estado': (form.get('estado') or 'enviada').strip(),
        'monto_estimado': monto_estimado,
        'monto_real': monto_real,
        'numero_remito': (form.get('numero_remito') or '').strip() or None,
        'fecha_recepcion': (form.get('fecha_recepcion') or '').strip() or None,
        'notas': (form.get('notas') or '').strip() or None,
    }
    return data, errors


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
        logger.exception('ordenes_compra.list failed')
        flash(f'No se pudo cargar el listado: {exc}', 'danger')
    total_pages = max(1, (total + _page_size() - 1) // _page_size())
    return render_template(
        'ordenes_compra/list.html',
        items=items,
        page=page,
        total_pages=total_pages,
        total=total,
        search=search,
    )


@bp.route('/nuevo', methods=['GET', 'POST'])
def create() -> str:
    try:
        db = get_supabase()
    except Exception as exc:
        logger.warning('ordenes_compra.create: get_supabase failed: %s', exc)
        flash('No se pudo conectar con la base de datos.', 'danger')
        return render_template(
            'ordenes_compra/form.html', item={}, mode='create', proveedores=[], estados=ESTADOS, errors={}
        )

    proveedores = _list_proveedores(db)

    if request.method == 'POST':
        data, errors = _parse_form(request.form)
        if errors:
            for msg in errors.values():
                flash(msg, 'danger')
            return render_template(
                'ordenes_compra/form.html',
                item=data,
                mode='create',
                proveedores=proveedores,
                estados=ESTADOS,
                errors=errors,
            )
        try:
            db.table('ordenes_compra').insert(data).execute()
            flash('Orden de compra creada.', 'success')
            return redirect(url_for('ordenes_compra.list_view'))
        except Exception as exc:
            logger.exception('ordenes_compra.create failed')
            flash(f'Error al crear orden: {exc}', 'danger')
            return render_template(
                'ordenes_compra/form.html',
                item=data,
                mode='create',
                proveedores=proveedores,
                estados=ESTADOS,
                errors=errors,
            )
    return render_template(
        'ordenes_compra/form.html',
        item={},
        mode='create',
        proveedores=proveedores,
        estados=ESTADOS,
        errors={},
    )


@bp.route('/<int:orden_id>')
def detail(orden_id: int) -> str:
    try:
        item = fetch_or_404('ordenes_compra', orden_id)
        proveedor = None
        if item.get('proveedor_id'):
            proveedor = safe_single('proveedores', item['proveedor_id'], select='id,nombre,email,telefono')
    except Exception as exc:
        logger.exception('ordenes_compra.detail failed')
        flash(f'Error al cargar orden: {exc}', 'danger')
        return redirect(url_for('ordenes_compra.list_view'))
    return render_template('ordenes_compra/detail.html', item=item, proveedor=proveedor)


@bp.route('/<int:orden_id>/editar', methods=['GET', 'POST'])
def update(orden_id: int) -> str:
    try:
        db = get_supabase()
        item = fetch_or_404('ordenes_compra', orden_id)
    except Exception as exc:
        logger.exception('ordenes_compra.update failed to load')
        flash(f'Error al cargar la orden: {exc}', 'danger')
        return redirect(url_for('ordenes_compra.list_view'))

    proveedores = _list_proveedores(db)

    if request.method == 'GET':
        item['_errors'] = {}
        return render_template(
            'ordenes_compra/form.html',
            item=item,
            mode='edit',
            orden_id=orden_id,
            proveedores=proveedores,
            estados=ESTADOS,
            errors={},
        )

    data, errors = _parse_form(request.form)
    if errors:
        for msg in errors.values():
            flash(msg, 'danger')
        merged = {**item, **request.form}
        merged['_errors'] = errors
        return render_template(
            'ordenes_compra/form.html',
            item=merged,
            mode='edit',
            orden_id=orden_id,
            proveedores=proveedores,
            estados=ESTADOS,
            errors=errors,
        )
    try:
        db.table('ordenes_compra').update(data).eq('id', orden_id).execute()
        flash('Orden actualizada.', 'success')
        return redirect(url_for('ordenes_compra.detail', orden_id=orden_id))
    except Exception as exc:
        logger.exception('ordenes_compra.update failed')
        flash(f'Error al actualizar orden: {exc}', 'danger')
        merged = {**item, **request.form}
        merged['_errors'] = errors
        return render_template(
            'ordenes_compra/form.html',
            item=merged,
            mode='edit',
            orden_id=orden_id,
            proveedores=proveedores,
            estados=ESTADOS,
            errors=errors,
        )


@bp.route('/<int:orden_id>/recibir', methods=['POST'])
def marcar_recibida(orden_id: int) -> str:
    payload = {
        'estado': 'recibida',
        'fecha_recepcion': datetime.now(timezone.utc).isoformat(),
    }
    numero_remito = (request.form.get('numero_remito') or '').strip()
    if numero_remito:
        payload['numero_remito'] = numero_remito
    monto_real_raw = (request.form.get('monto_real') or '').strip()
    if monto_real_raw:
        payload['monto_real'] = to_float(monto_real_raw)
    try:
        get_supabase().table('ordenes_compra').update(payload).eq('id', orden_id).execute()
        flash('Orden marcada como recibida.', 'success')
    except Exception as exc:
        logger.exception('ordenes_compra.recibir failed')
        flash(f'Error al marcar como recibida: {exc}', 'danger')
    return redirect(url_for('ordenes_compra.detail', orden_id=orden_id))


@bp.route('/<int:orden_id>/cancelar', methods=['POST'])
def cancelar(orden_id: int) -> str:
    try:
        get_supabase().table('ordenes_compra').update({'estado': 'cancelada'}).eq('id', orden_id).execute()
        flash('Orden cancelada.', 'success')
    except Exception as exc:
        logger.exception('ordenes_compra.cancelar failed')
        flash(f'Error al cancelar: {exc}', 'danger')
    return redirect(url_for('ordenes_compra.detail', orden_id=orden_id))


@bp.route('/<int:orden_id>/eliminar', methods=['POST'])
def delete(orden_id: int) -> str:
    try:
        get_supabase().table('ordenes_compra').delete().eq('id', orden_id).execute()
        flash('Orden eliminada.', 'success')
    except Exception as exc:
        logger.exception('ordenes_compra.delete failed')
        flash(f'Error al eliminar: {exc}', 'danger')
    return redirect(url_for('ordenes_compra.list_view'))
