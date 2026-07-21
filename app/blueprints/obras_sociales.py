"""Obras sociales blueprint — simple CRUD."""
from __future__ import annotations

import logging
from typing import Any

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from db import get_supabase
from app.utils import PAGE_SIZE_DEFAULT, to_bool, to_float

bp = Blueprint('obras_sociales', __name__)
logger = logging.getLogger(__name__)


def _page_size() -> int:
    return PAGE_SIZE_DEFAULT


def _fetch_page(db: Any, page: int, search: str) -> tuple[list[dict[str, Any]], int]:
    start = (page - 1) * _page_size()
    end = start + _page_size() - 1
    query = db.table('obras_sociales').select('*', count='exact')
    if search:
        like = f'%{search}%'
        query = query.or_(f'nombre.ilike.{like},codigo.ilike.{like},email_contacto.ilike.{like}')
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
        logger.exception('obras_sociales.list failed')
        flash(f'No se pudo cargar el listado: {exc}', 'danger')
        items, total = [], 0
    total_pages = max(1, (total + _page_size() - 1) // _page_size())
    return render_template('obras_sociales/list.html', items=items, page=page, total_pages=total_pages, total=total, search=search)


@bp.route('/nuevo', methods=['GET', 'POST'])
def create() -> str:
    if request.method == 'POST':
        data = _parse_form(request.form)
        if not data['nombre'] or not data['codigo']:
            flash('Nombre y código son obligatorios.', 'danger')
            return render_template('obras_sociales/form.html', item=data, mode='create')
        try:
            get_supabase().table('obras_sociales').insert(data).execute()
            flash('Obra social creada correctamente.', 'success')
            return redirect(url_for('obras_sociales.list_view'))
        except Exception as exc:
            logger.exception('obras_sociales.create failed')
            flash(f'Error al crear obra social: {exc}', 'danger')
            return render_template('obras_sociales/form.html', item=data, mode='create')
    return render_template('obras_sociales/form.html', item={}, mode='create')


@bp.route('/<int:obra_social_id>')
def detail(obra_social_id: int) -> str:
    try:
        resp = get_supabase().table('obras_sociales').select('*').eq('id', obra_social_id).single().execute()
        item = resp.data
        if not item:
            abort(404)
    except Exception as exc:
        logger.exception('obras_sociales.detail failed')
        flash(f'Error al cargar obra social: {exc}', 'danger')
        return redirect(url_for('obras_sociales.list_view'))
    return render_template('obras_sociales/detail.html', item=item)


@bp.route('/<int:obra_social_id>/editar', methods=['GET', 'POST'])
def update(obra_social_id: int) -> str:
    db = get_supabase()
    if request.method == 'GET':
        resp = db.table('obras_sociales').select('*').eq('id', obra_social_id).single().execute()
        item = resp.data
        if not item:
            abort(404)
        return render_template('obras_sociales/form.html', item=item, mode='edit', obra_social_id=obra_social_id)

    data = _parse_form(request.form)
    if not data['nombre'] or not data['codigo']:
        flash('Nombre y código son obligatorios.', 'danger')
        return render_template('obras_sociales/form.html', item=data, mode='edit', obra_social_id=obra_social_id)
    try:
        db.table('obras_sociales').update(data).eq('id', obra_social_id).execute()
        flash('Obra social actualizada.', 'success')
        return redirect(url_for('obras_sociales.detail', obra_social_id=obra_social_id))
    except Exception as exc:
        logger.exception('obras_sociales.update failed')
        flash(f'Error al actualizar obra social: {exc}', 'danger')
        return render_template('obras_sociales/form.html', item=data, mode='edit', obra_social_id=obra_social_id)


@bp.route('/<int:obra_social_id>/eliminar', methods=['POST'])
def delete(obra_social_id: int) -> str:
    try:
        get_supabase().table('obras_sociales').delete().eq('id', obra_social_id).execute()
        flash('Obra social eliminada.', 'success')
    except Exception as exc:
        logger.exception('obras_sociales.delete failed')
        flash(f'Error al eliminar obra social: {exc}', 'danger')
    return redirect(url_for('obras_sociales.list_view'))


def _parse_form(form: Any) -> dict[str, Any]:
    return {
        'nombre': (form.get('nombre') or '').strip(),
        'codigo': (form.get('codigo') or '').strip(),
        'porcentaje_cobro': to_float(form.get('porcentaje_cobro')),
        'email_contacto': (form.get('email_contacto') or '').strip() or None,
        'activo': to_bool(form.get('activo'), default=True),
    }