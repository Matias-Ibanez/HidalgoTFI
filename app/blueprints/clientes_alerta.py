"""Clientes en alerta blueprint — manages callback registrations from n8n."""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from db import get_supabase
from app.utils import PAGE_SIZE_DEFAULT

bp = Blueprint('clientes_alerta', __name__)
logger = logging.getLogger(__name__)

ESTADOS = ['pendiente', 'notificado', 'cancelado']


def _page_size() -> int:
    return PAGE_SIZE_DEFAULT


def _list_productos(db: Any) -> list[dict[str, Any]]:
    resp = db.table('productos').select('id,nombre').eq('activo', True).order('nombre').execute()
    return list(resp.data or [])


def _fetch_page(db: Any, page: int, search: str, show_all: bool) -> tuple[list[dict[str, Any]], int]:
    start = (page - 1) * _page_size()
    end = start + _page_size() - 1
    query = db.table('clientes_alerta').select('*', count='exact')
    if not show_all:
        query = query.eq('estado', 'pendiente')
    if search:
        like = f'%{search}%'
        query = query.or_(
            f'nombre_paciente.ilike.{like},telefono.ilike.{like},medicamento_nombre.ilike.{like}'
        )
    response = query.order('fecha_solicitud', desc=True).range(start, end).execute()
    return list(response.data or []), int(response.count or 0)


@bp.route('/')
def list_view() -> str:
    page = max(1, int(request.args.get('page', 1) or 1))
    search = (request.args.get('q') or '').strip()
    show_all = request.args.get('all') == '1'
    try:
        db = get_supabase()
        items, total = _fetch_page(db, page, search, show_all)
    except Exception as exc:
        logger.exception('clientes_alerta.list failed')
        flash(f'No se pudo cargar el listado: {exc}', 'danger')
        items, total = [], 0
    total_pages = max(1, (total + _page_size() - 1) // _page_size())
    return render_template(
        'clientes_alerta/list.html',
        items=items,
        page=page,
        total_pages=total_pages,
        total=total,
        search=search,
        show_all=show_all,
    )


@bp.route('/nuevo', methods=['GET', 'POST'])
def create() -> str:
    db = get_supabase()
    if request.method == 'POST':
        telefono = (request.form.get('telefono') or '').strip()
        nombre_paciente = (request.form.get('nombre_paciente') or '').strip()
        medicamento_nombre = (request.form.get('medicamento_nombre') or '').strip()
        if not telefono or not nombre_paciente or not medicamento_nombre:
            flash('Teléfono, nombre del paciente y medicamento son obligatorios.', 'danger')
            return render_template('clientes_alerta/form.html', item=request.form, mode='create', productos=_list_productos(db), estados=ESTADOS)

        producto_raw = (request.form.get('producto_id') or '').strip()
        data = {
            'telefono': telefono,
            'nombre_paciente': nombre_paciente,
            'medicamento_nombre': medicamento_nombre,
            'producto_id': int(producto_raw) if producto_raw else None,
            'fecha_solicitud': datetime.now(timezone.utc).isoformat(),
            'estado': (request.form.get('estado') or 'pendiente').strip(),
            'notas': (request.form.get('notas') or '').strip() or None,
        }
        try:
            db.table('clientes_alerta').insert(data).execute()
            flash('Cliente en alerta registrado.', 'success')
            return redirect(url_for('clientes_alerta.list_view'))
        except Exception as exc:
            logger.exception('clientes_alerta.create failed')
            flash(f'Error al registrar cliente en alerta: {exc}', 'danger')
            return render_template('clientes_alerta/form.html', item=request.form, mode='create', productos=_list_productos(db), estados=ESTADOS)

    return render_template('clientes_alerta/form.html', item={}, mode='create', productos=_list_productos(db), estados=ESTADOS)


@bp.route('/<int:cliente_id>')
def detail(cliente_id: int) -> str:
    db = get_supabase()
    try:
        resp = db.table('clientes_alerta').select('*').eq('id', cliente_id).single().execute()
        item = resp.data
        if not item:
            abort(404)
        producto = None
        if item.get('producto_id'):
            pr = db.table('productos').select('id,nombre').eq('id', item['producto_id']).single().execute()
            producto = pr.data
    except Exception as exc:
        logger.exception('clientes_alerta.detail failed')
        flash(f'Error al cargar cliente en alerta: {exc}', 'danger')
        return redirect(url_for('clientes_alerta.list_view'))
    return render_template('clientes_alerta/detail.html', item=item, producto=producto)


@bp.route('/<int:cliente_id>/editar', methods=['GET', 'POST'])
def update(cliente_id: int) -> str:
    db = get_supabase()
    if request.method == 'GET':
        resp = db.table('clientes_alerta').select('*').eq('id', cliente_id).single().execute()
        item = resp.data
        if not item:
            abort(404)
        return render_template(
            'clientes_alerta/form.html', item=item, mode='edit', cliente_id=cliente_id,
            productos=_list_productos(db), estados=ESTADOS,
        )

    producto_raw = (request.form.get('producto_id') or '').strip()
    data = {
        'telefono': (request.form.get('telefono') or '').strip(),
        'nombre_paciente': (request.form.get('nombre_paciente') or '').strip(),
        'medicamento_nombre': (request.form.get('medicamento_nombre') or '').strip(),
        'producto_id': int(producto_raw) if producto_raw else None,
        'estado': (request.form.get('estado') or 'pendiente').strip(),
        'notas': (request.form.get('notas') or '').strip() or None,
    }
    if data['estado'] == 'notificado' and not any(k in data for k in ('fecha_notificacion',)):
        data['fecha_notificacion'] = datetime.now(timezone.utc).isoformat()
    if not data['telefono'] or not data['nombre_paciente'] or not data['medicamento_nombre']:
        flash('Teléfono, nombre del paciente y medicamento son obligatorios.', 'danger')
        return render_template(
            'clientes_alerta/form.html', item=request.form, mode='edit', cliente_id=cliente_id,
            productos=_list_productos(db), estados=ESTADOS,
        )
    try:
        db.table('clientes_alerta').update(data).eq('id', cliente_id).execute()
        flash('Cliente en alerta actualizado.', 'success')
        return redirect(url_for('clientes_alerta.detail', cliente_id=cliente_id))
    except Exception as exc:
        logger.exception('clientes_alerta.update failed')
        flash(f'Error al actualizar: {exc}', 'danger')
        return render_template(
            'clientes_alerta/form.html', item=request.form, mode='edit', cliente_id=cliente_id,
            productos=_list_productos(db), estados=ESTADOS,
        )


@bp.route('/<int:cliente_id>/eliminar', methods=['POST'])
def delete(cliente_id: int) -> str:
    try:
        get_supabase().table('clientes_alerta').delete().eq('id', cliente_id).execute()
        flash('Cliente en alerta eliminado.', 'success')
    except Exception as exc:
        logger.exception('clientes_alerta.delete failed')
        flash(f'Error al eliminar: {exc}', 'danger')
    return redirect(url_for('clientes_alerta.list_view'))