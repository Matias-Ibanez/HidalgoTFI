"""Clientes en alerta blueprint — manages callback registrations from n8n."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from flask import Blueprint, flash, redirect, render_template, request, url_for

from app.errors import fetch_or_404, safe_single
from app.utils import PAGE_SIZE_DEFAULT
from db import get_supabase

bp = Blueprint('clientes_alerta', __name__)
logger = logging.getLogger(__name__)

ESTADOS = ['pendiente', 'notificado', 'cancelado']


def _page_size() -> int:
    return PAGE_SIZE_DEFAULT


def _list_productos(db: Any) -> list[dict[str, Any]]:
    try:
        resp = db.table('productos').select('id,nombre').eq('activo', True).order('nombre').execute()
    except Exception as exc:
        logger.warning('clientes_alerta._list_productos failed: %s', exc)
        return []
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


def _parse_producto_id(raw: str) -> int | None:
    raw = (raw or '').strip()
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


@bp.route('/')
def list_view() -> str:
    page = max(1, int(request.args.get('page', 1) or 1))
    search = (request.args.get('q') or '').strip()
    show_all = request.args.get('all') == '1'
    items: list[dict[str, Any]] = []
    total = 0
    try:
        db = get_supabase()
        items, total = _fetch_page(db, page, search, show_all)
    except Exception as exc:
        logger.exception('clientes_alerta.list failed')
        flash(f'No se pudo cargar el listado: {exc}', 'danger')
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
    try:
        db = get_supabase()
    except Exception as exc:
        logger.warning('clientes_alerta.create: get_supabase failed: %s', exc)
        flash('No se pudo conectar con la base de datos.', 'danger')
        return render_template(
            'clientes_alerta/form.html', item={}, mode='create', productos=[], estados=ESTADOS, errors={}
        )

    productos = _list_productos(db)

    if request.method == 'POST':
        telefono = (request.form.get('telefono') or '').strip()
        nombre_paciente = (request.form.get('nombre_paciente') or '').strip()
        medicamento_nombre = (request.form.get('medicamento_nombre') or '').strip()
        errors: dict[str, str] = {}
        if not telefono:
            errors['telefono'] = 'El teléfono es obligatorio.'
        if not nombre_paciente:
            errors['nombre_paciente'] = 'El nombre del paciente es obligatorio.'
        if not medicamento_nombre:
            errors['medicamento_nombre'] = 'El medicamento es obligatorio.'

        data = {
            'telefono': telefono,
            'nombre_paciente': nombre_paciente,
            'medicamento_nombre': medicamento_nombre,
            'producto_id': _parse_producto_id(request.form.get('producto_id')),
            'fecha_solicitud': datetime.now(timezone.utc).isoformat(),
            'estado': (request.form.get('estado') or 'pendiente').strip(),
            'notas': (request.form.get('notas') or '').strip() or None,
        }
        if errors:
            for msg in errors.values():
                flash(msg, 'danger')
            return render_template(
                'clientes_alerta/form.html',
                item=request.form,
                mode='create',
                productos=productos,
                estados=ESTADOS,
                errors=errors,
            )
        try:
            db.table('clientes_alerta').insert(data).execute()
            flash('Cliente en alerta registrado.', 'success')
            return redirect(url_for('clientes_alerta.list_view'))
        except Exception as exc:
            logger.exception('clientes_alerta.create failed')
            flash(f'Error al registrar cliente en alerta: {exc}', 'danger')
            return render_template(
                'clientes_alerta/form.html',
                item=request.form,
                mode='create',
                productos=productos,
                estados=ESTADOS,
                errors=errors,
            )

    return render_template(
        'clientes_alerta/form.html',
        item={},
        mode='create',
        productos=productos,
        estados=ESTADOS,
        errors={},
    )


@bp.route('/<int:cliente_id>')
def detail(cliente_id: int) -> str:
    try:
        item = fetch_or_404('clientes_alerta', cliente_id)
        producto = None
        if item.get('producto_id'):
            producto = safe_single('productos', item['producto_id'], select='id,nombre')
    except Exception as exc:
        logger.exception('clientes_alerta.detail failed')
        flash(f'Error al cargar cliente en alerta: {exc}', 'danger')
        return redirect(url_for('clientes_alerta.list_view'))
    return render_template('clientes_alerta/detail.html', item=item, producto=producto)


@bp.route('/<int:cliente_id>/editar', methods=['GET', 'POST'])
def update(cliente_id: int) -> str:
    try:
        db = get_supabase()
        item = fetch_or_404('clientes_alerta', cliente_id)
    except Exception as exc:
        logger.exception('clientes_alerta.update failed to load')
        flash(f'Error al cargar: {exc}', 'danger')
        return redirect(url_for('clientes_alerta.list_view'))

    productos = _list_productos(db)

    if request.method == 'GET':
        item['_errors'] = {}
        return render_template(
            'clientes_alerta/form.html',
            item=item,
            mode='edit',
            cliente_id=cliente_id,
            productos=productos,
            estados=ESTADOS,
            errors={},
        )

    data = {
        'telefono': (request.form.get('telefono') or '').strip(),
        'nombre_paciente': (request.form.get('nombre_paciente') or '').strip(),
        'medicamento_nombre': (request.form.get('medicamento_nombre') or '').strip(),
        'producto_id': _parse_producto_id(request.form.get('producto_id')),
        'estado': (request.form.get('estado') or 'pendiente').strip(),
        'notas': (request.form.get('notas') or '').strip() or None,
    }
    if data['estado'] == 'notificado':
        data['fecha_notificacion'] = datetime.now(timezone.utc).isoformat()
    errors: dict[str, str] = {}
    if not data['telefono']:
        errors['telefono'] = 'El teléfono es obligatorio.'
    if not data['nombre_paciente']:
        errors['nombre_paciente'] = 'El nombre del paciente es obligatorio.'
    if not data['medicamento_nombre']:
        errors['medicamento_nombre'] = 'El medicamento es obligatorio.'
    if errors:
        for msg in errors.values():
            flash(msg, 'danger')
        merged = {**item, **request.form}
        merged['_errors'] = errors
        return render_template(
            'clientes_alerta/form.html',
            item=merged,
            mode='edit',
            cliente_id=cliente_id,
            productos=productos,
            estados=ESTADOS,
            errors=errors,
        )
    try:
        db.table('clientes_alerta').update(data).eq('id', cliente_id).execute()
        flash('Cliente en alerta actualizado.', 'success')
        return redirect(url_for('clientes_alerta.detail', cliente_id=cliente_id))
    except Exception as exc:
        logger.exception('clientes_alerta.update failed')
        flash(f'Error al actualizar: {exc}', 'danger')
        merged = {**item, **request.form}
        merged['_errors'] = errors
        return render_template(
            'clientes_alerta/form.html',
            item=merged,
            mode='edit',
            cliente_id=cliente_id,
            productos=productos,
            estados=ESTADOS,
            errors=errors,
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
