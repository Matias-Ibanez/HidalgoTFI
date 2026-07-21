"""Órdenes de compra blueprint — CRUD + marcar_recibida / cancelar actions."""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from db import get_supabase
from app.utils import PAGE_SIZE_DEFAULT, to_float

bp = Blueprint('ordenes_compra', __name__)
logger = logging.getLogger(__name__)

ESTADOS = ['enviada', 'recibida', 'cancelada']


def _page_size() -> int:
    return PAGE_SIZE_DEFAULT


def _list_proveedores(db: Any) -> list[dict[str, Any]]:
    resp = db.table('proveedores').select('id,nombre').order('nombre').execute()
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
        prov_resp = db.table('proveedores').select('id,nombre').in_('id', list(proveedor_ids)).execute()
        name_map = {p['id']: p.get('nombre') or 'Desconocido' for p in (prov_resp.data or [])}
        for o in items:
            o['proveedor_nombre'] = name_map.get(o.get('proveedor_id'), 'Desconocido')
    return items, total


def _parse_form(form: Any) -> dict[str, Any]:
    proveedor_raw = (form.get('proveedor_id') or '').strip()
    fecha_orden_raw = (form.get('fecha_orden') or '').strip()
    return {
        'proveedor_id': int(proveedor_raw) if proveedor_raw else None,
        'fecha_orden': fecha_orden_raw or datetime.now(timezone.utc).isoformat(),
        'estado': (form.get('estado') or 'enviada').strip(),
        'monto_estimado': to_float(form.get('monto_estimado')),
        'monto_real': to_float(form.get('monto_real')) if (form.get('monto_real') or '').strip() else None,
        'numero_remito': (form.get('numero_remito') or '').strip() or None,
        'fecha_recepcion': (form.get('fecha_recepcion') or '').strip() or None,
        'notas': (form.get('notas') or '').strip() or None,
    }


@bp.route('/')
def list_view() -> str:
    page = max(1, int(request.args.get('page', 1) or 1))
    search = (request.args.get('q') or '').strip()
    try:
        db = get_supabase()
        items, total = _fetch_page(db, page, search)
    except Exception as exc:
        logger.exception('ordenes_compra.list failed')
        flash(f'No se pudo cargar el listado: {exc}', 'danger')
        items, total = [], 0
    total_pages = max(1, (total + _page_size() - 1) // _page_size())
    return render_template('ordenes_compra/list.html', items=items, page=page, total_pages=total_pages, total=total, search=search)


@bp.route('/nuevo', methods=['GET', 'POST'])
def create() -> str:
    db = get_supabase()
    if request.method == 'POST':
        data = _parse_form(request.form)
        if not data['proveedor_id']:
            flash('Proveedor es obligatorio.', 'danger')
            return render_template('ordenes_compra/form.html', item=data, mode='create', proveedores=_list_proveedores(db), estados=ESTADOS)
        try:
            db.table('ordenes_compra').insert(data).execute()
            flash('Orden de compra creada.', 'success')
            return redirect(url_for('ordenes_compra.list_view'))
        except Exception as exc:
            logger.exception('ordenes_compra.create failed')
            flash(f'Error al crear orden: {exc}', 'danger')
            return render_template('ordenes_compra/form.html', item=data, mode='create', proveedores=_list_proveedores(db), estados=ESTADOS)
    return render_template('ordenes_compra/form.html', item={}, mode='create', proveedores=_list_proveedores(db), estados=ESTADOS)


@bp.route('/<int:orden_id>')
def detail(orden_id: int) -> str:
    db = get_supabase()
    try:
        resp = db.table('ordenes_compra').select('*').eq('id', orden_id).single().execute()
        item = resp.data
        if not item:
            abort(404)
        proveedor = None
        if item.get('proveedor_id'):
            pr = db.table('proveedores').select('id,nombre,email,telefono').eq('id', item['proveedor_id']).single().execute()
            proveedor = pr.data
    except Exception as exc:
        logger.exception('ordenes_compra.detail failed')
        flash(f'Error al cargar orden: {exc}', 'danger')
        return redirect(url_for('ordenes_compra.list_view'))
    return render_template('ordenes_compra/detail.html', item=item, proveedor=proveedor)


@bp.route('/<int:orden_id>/editar', methods=['GET', 'POST'])
def update(orden_id: int) -> str:
    db = get_supabase()
    if request.method == 'GET':
        resp = db.table('ordenes_compra').select('*').eq('id', orden_id).single().execute()
        item = resp.data
        if not item:
            abort(404)
        return render_template(
            'ordenes_compra/form.html', item=item, mode='edit', orden_id=orden_id,
            proveedores=_list_proveedores(db), estados=ESTADOS,
        )

    data = _parse_form(request.form)
    if not data['proveedor_id']:
        flash('Proveedor es obligatorio.', 'danger')
        return render_template(
            'ordenes_compra/form.html', item=request.form, mode='edit', orden_id=orden_id,
            proveedores=_list_proveedores(db), estados=ESTADOS,
        )
    try:
        db.table('ordenes_compra').update(data).eq('id', orden_id).execute()
        flash('Orden actualizada.', 'success')
        return redirect(url_for('ordenes_compra.detail', orden_id=orden_id))
    except Exception as exc:
        logger.exception('ordenes_compra.update failed')
        flash(f'Error al actualizar orden: {exc}', 'danger')
        return render_template(
            'ordenes_compra/form.html', item=request.form, mode='edit', orden_id=orden_id,
            proveedores=_list_proveedores(db), estados=ESTADOS,
        )


@bp.route('/<int:orden_id>/recibir', methods=['POST'])
def marcar_recibida(orden_id: int) -> str:
    db = get_supabase()
    payload = {
        'estado': 'recibida',
        'fecha_recepcion': datetime.now(timezone.utc).isoformat(),
    }
    numero_remito = (request.form.get('numero_remito') or '').strip()
    if numero_remito:
        payload['numero_remito'] = numero_remito
    if (request.form.get('monto_real') or '').strip():
        payload['monto_real'] = to_float(request.form.get('monto_real'))
    try:
        db.table('ordenes_compra').update(payload).eq('id', orden_id).execute()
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