"""Obras sociales blueprint — simple CRUD."""

from __future__ import annotations

import logging
from typing import Any

from flask import Blueprint, flash, redirect, render_template, request, url_for

from app.errors import fetch_or_404
from app.utils import PAGE_SIZE_DEFAULT, to_bool, to_float
from db import get_supabase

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


def _parse_form(form: Any) -> tuple[dict[str, Any], dict[str, str]]:
    errors: dict[str, str] = {}
    nombre = (form.get('nombre') or '').strip()
    codigo = (form.get('codigo') or '').strip()
    if not nombre:
        errors['nombre'] = 'El nombre es obligatorio.'
    if not codigo:
        errors['codigo'] = 'El código es obligatorio.'

    porcentaje_cobro = to_float(form.get('porcentaje_cobro'))
    if porcentaje_cobro < 0 or porcentaje_cobro > 100:
        errors['porcentaje_cobro'] = 'El porcentaje debe estar entre 0 y 100.'

    data = {
        'nombre': nombre,
        'codigo': codigo,
        'porcentaje_cobro': porcentaje_cobro,
        'email_contacto': (form.get('email_contacto') or '').strip() or None,
        'activo': to_bool(form.get('activo'), default=True),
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
        logger.exception('obras_sociales.list failed')
        flash(f'No se pudo cargar el listado: {exc}', 'danger')
    total_pages = max(1, (total + _page_size() - 1) // _page_size())
    return render_template(
        'obras_sociales/list.html',
        items=items,
        page=page,
        total_pages=total_pages,
        total=total,
        search=search,
    )


@bp.route('/nuevo', methods=['GET', 'POST'])
def create() -> str:
    if request.method == 'POST':
        data, errors = _parse_form(request.form)
        if errors:
            for msg in errors.values():
                flash(msg, 'danger')
            return render_template('obras_sociales/form.html', item=data, mode='create', errors=errors)
        try:
            get_supabase().table('obras_sociales').insert(data).execute()
            flash('Obra social creada correctamente.', 'success')
            return redirect(url_for('obras_sociales.list_view'))
        except Exception as exc:
            logger.exception('obras_sociales.create failed')
            flash(f'Error al crear obra social: {exc}', 'danger')
            return render_template('obras_sociales/form.html', item=data, mode='create', errors=errors)
    return render_template('obras_sociales/form.html', item={}, mode='create', errors={})


@bp.route('/<int:obra_social_id>')
def detail(obra_social_id: int) -> str:
    try:
        item = fetch_or_404('obras_sociales', obra_social_id)
    except Exception as exc:
        logger.exception('obras_sociales.detail failed')
        flash(f'Error al cargar obra social: {exc}', 'danger')
        return redirect(url_for('obras_sociales.list_view'))
    return render_template('obras_sociales/detail.html', item=item)


@bp.route('/<int:obra_social_id>/editar', methods=['GET', 'POST'])
def update(obra_social_id: int) -> str:
    try:
        item = fetch_or_404('obras_sociales', obra_social_id)
    except Exception as exc:
        logger.exception('obras_sociales.update failed to load')
        flash(f'Error al cargar la obra social: {exc}', 'danger')
        return redirect(url_for('obras_sociales.list_view'))

    if request.method == 'GET':
        item['_errors'] = {}
        return render_template(
            'obras_sociales/form.html', item=item, mode='edit', obra_social_id=obra_social_id, errors={}
        )

    data, errors = _parse_form(request.form)
    if errors:
        for msg in errors.values():
            flash(msg, 'danger')
        data['_errors'] = errors
        return render_template(
            'obras_sociales/form.html', item=data, mode='edit', obra_social_id=obra_social_id, errors=errors
        )
    try:
        get_supabase().table('obras_sociales').update(data).eq('id', obra_social_id).execute()
        flash('Obra social actualizada.', 'success')
        return redirect(url_for('obras_sociales.detail', obra_social_id=obra_social_id))
    except Exception as exc:
        logger.exception('obras_sociales.update failed')
        flash(f'Error al actualizar obra social: {exc}', 'danger')
        return render_template(
            'obras_sociales/form.html', item=data, mode='edit', obra_social_id=obra_social_id, errors=errors
        )


@bp.route('/<int:obra_social_id>/eliminar', methods=['POST'])
def delete(obra_social_id: int) -> str:
    try:
        get_supabase().table('obras_sociales').delete().eq('id', obra_social_id).execute()
        flash('Obra social eliminada.', 'success')
    except Exception as exc:
        logger.exception('obras_sociales.delete failed')
        flash(f'Error al eliminar obra social: {exc}', 'danger')
    return redirect(url_for('obras_sociales.list_view'))
