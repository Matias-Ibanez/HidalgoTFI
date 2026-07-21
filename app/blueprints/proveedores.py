"""Proveedores blueprint — CRUD for suppliers."""
from __future__ import annotations

import logging
from typing import Any

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from db import get_supabase
from app.utils import PAGE_SIZE_DEFAULT, to_bool

bp = Blueprint('proveedores', __name__)
logger = logging.getLogger(__name__)


def _page_size() -> int:
    return PAGE_SIZE_DEFAULT


def _fetch_page(db: Any, page: int, search: str) -> tuple[list[dict[str, Any]], int]:
    start = (page - 1) * _page_size()
    end = start + _page_size() - 1
    query = db.table('proveedores').select('*', count='exact')
    if search:
        like = f'%{search}%'
        query = query.or_(f'nombre.ilike.{like},email.ilike.{like},drogueria.ilike.{like}')
    response = query.order('nombre').range(start, end).execute()
    return list(response.data or []), int(response.count or 0)


@bp.route('/')
def list_view() -> str:
    page = max(1, int(request.args.get('page', 1) or 1))
    search = (request.args.get('q') or '').strip()
    try:
        db = get_supabase()
        items, total = _fetch_page(db, page, search)
    except Exception as exc:
        logger.exception('proveedores.list failed')
        flash(f'No se pudo cargar el listado de proveedores: {exc}', 'danger')
        items, total = [], 0

    total_pages = max(1, (total + _page_size() - 1) // _page_size())
    return render_template(
        'proveedores/list.html',
        items=items,
        page=page,
        total_pages=total_pages,
        total=total,
        search=search,
    )


@bp.route('/nuevo', methods=['GET', 'POST'])
def create() -> str:
    if request.method == 'POST':
        data = {
            'nombre': (request.form.get('nombre') or '').strip(),
            'email': (request.form.get('email') or '').strip() or None,
            'telefono': (request.form.get('telefono') or '').strip() or None,
            'drogueria': (request.form.get('drogueria') or '').strip() or None,
            'activo': to_bool(request.form.get('activo')),
        }
        if not data['nombre']:
            flash('El nombre es obligatorio.', 'danger')
            return render_template('proveedores/form.html', item=data, mode='create')
        try:
            get_supabase().table('proveedores').insert(data).execute()
            flash('Proveedor creado correctamente.', 'success')
            return redirect(url_for('proveedores.list_view'))
        except Exception as exc:
            logger.exception('proveedores.create failed')
            flash(f'Error al crear proveedor: {exc}', 'danger')
            return render_template('proveedores/form.html', item=data, mode='create')

    return render_template('proveedores/form.html', item={}, mode='create')


@bp.route('/<int:proveedor_id>')
def detail(proveedor_id: int) -> str:
    try:
        db = get_supabase()
        resp = db.table('proveedores').select('*').eq('id', proveedor_id).single().execute()
        item = resp.data
        if not item:
            abort(404)
        productos_resp = db.table('productos').select('id,nombre,activo').eq('proveedor_id', proveedor_id).order('nombre').execute()
        productos = list(productos_resp.data or [])
    except Exception as exc:
        logger.exception('proveedores.detail failed')
        flash(f'Error al cargar proveedor: {exc}', 'danger')
        return redirect(url_for('proveedores.list_view'))
    return render_template('proveedores/detail.html', item=item, productos=productos)


@bp.route('/<int:proveedor_id>/editar', methods=['GET', 'POST'])
def update(proveedor_id: int) -> str:
    db = get_supabase()
    if request.method == 'GET':
        resp = db.table('proveedores').select('*').eq('id', proveedor_id).single().execute()
        item = resp.data
        if not item:
            abort(404)
        return render_template('proveedores/form.html', item=item, mode='edit', proveedor_id=proveedor_id)

    data = {
        'nombre': (request.form.get('nombre') or '').strip(),
        'email': (request.form.get('email') or '').strip() or None,
        'telefono': (request.form.get('telefono') or '').strip() or None,
        'drogueria': (request.form.get('drogueria') or '').strip() or None,
        'activo': to_bool(request.form.get('activo')),
    }
    if not data['nombre']:
        flash('El nombre es obligatorio.', 'danger')
        return render_template('proveedores/form.html', item=data, mode='edit', proveedor_id=proveedor_id)

    try:
        db.table('proveedores').update(data).eq('id', proveedor_id).execute()
        flash('Proveedor actualizado.', 'success')
        return redirect(url_for('proveedores.detail', proveedor_id=proveedor_id))
    except Exception as exc:
        logger.exception('proveedores.update failed')
        flash(f'Error al actualizar proveedor: {exc}', 'danger')
        return render_template('proveedores/form.html', item=data, mode='edit', proveedor_id=proveedor_id)


@bp.route('/<int:proveedor_id>/eliminar', methods=['POST'])
def delete(proveedor_id: int) -> str:
    try:
        get_supabase().table('proveedores').delete().eq('id', proveedor_id).execute()
        flash('Proveedor eliminado.', 'success')
    except Exception as exc:
        logger.exception('proveedores.delete failed')
        flash(f'Error al eliminar proveedor: {exc}', 'danger')
    return redirect(url_for('proveedores.list_view'))