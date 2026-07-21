"""Recetas blueprint — CRUD for prescriptions."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from flask import Blueprint, flash, redirect, render_template, request, url_for

from app.errors import fetch_or_404, safe_single
from app.utils import PAGE_SIZE_DEFAULT
from db import get_supabase

bp = Blueprint('recetas', __name__)
logger = logging.getLogger(__name__)

ESTADOS = ['dispensada', 'pendiente', 'rechazada']


def _page_size() -> int:
    return PAGE_SIZE_DEFAULT


def _safe_table(db: Any, table: str, *, select: str = '*', **filters: Any) -> list[dict[str, Any]]:
    try:
        q = db.table(table).select(select)
        for key, value in filters.items():
            q = q.eq(key, value)
        resp = q.order('nombre').execute()
    except Exception as exc:
        logger.warning('recetas._safe_table(%s) failed: %s', table, exc)
        return []
    return list(resp.data or [])


def _list_productos(db: Any) -> list[dict[str, Any]]:
    return _safe_table(db, 'productos', select='id,nombre')


def _list_obras_sociales(db: Any) -> list[dict[str, Any]]:
    return _safe_table(db, 'obras_sociales', select='id,nombre,codigo', activo=True)


def _fetch_page(db: Any, page: int, search: str) -> tuple[list[dict[str, Any]], int]:
    start = (page - 1) * _page_size()
    end = start + _page_size() - 1
    query = db.table('recetas').select('*', count='exact')
    if search:
        like = f'%{search}%'
        query = query.or_(
            f'nombre_paciente.ilike.{like},paciente_dni.ilike.{like},medico_nombre.ilike.{like},medicamento_nombre.ilike.{like}'
        )
    response = query.order('fecha', desc=True).range(start, end).execute()
    return list(response.data or []), int(response.count or 0)


def _resolve_obra_social(obras: list[dict[str, Any]], raw: str) -> tuple[int | None, str]:
    raw = (raw or '').strip()
    if not raw:
        return None, 'Particular'
    try:
        oid = int(raw)
    except ValueError:
        return None, 'Particular'
    match = next((o for o in obras if o['id'] == oid), None)
    return (oid, (match.get('nombre') if match else 'Particular') or 'Particular')


def _resolve_producto_id(raw: str) -> int | None:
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
    items: list[dict[str, Any]] = []
    total = 0
    try:
        db = get_supabase()
        items, total = _fetch_page(db, page, search)
    except Exception as exc:
        logger.exception('recetas.list failed')
        flash(f'No se pudo cargar el listado de recetas: {exc}', 'danger')
    total_pages = max(1, (total + _page_size() - 1) // _page_size())
    return render_template(
        'recetas/list.html', items=items, page=page, total_pages=total_pages, total=total, search=search
    )


@bp.route('/nuevo', methods=['GET', 'POST'])
def create() -> str:
    try:
        db = get_supabase()
    except Exception as exc:
        logger.warning('recetas.create: get_supabase failed: %s', exc)
        flash('No se pudo conectar con la base de datos.', 'danger')
        return render_template(
            'recetas/form.html', item={}, mode='create', productos=[], obras=[], estados=ESTADOS, errors={}
        )

    productos = _list_productos(db)
    obras = _list_obras_sociales(db)

    if request.method == 'POST':
        medicamento_nombre = (request.form.get('medicamento_nombre') or '').strip()
        nombre_paciente = (request.form.get('nombre_paciente') or '').strip()
        errors: dict[str, str] = {}
        if not medicamento_nombre:
            errors['medicamento_nombre'] = 'El nombre del medicamento es obligatorio (es un snapshot).'
        if not nombre_paciente:
            errors['nombre_paciente'] = 'El nombre del paciente es obligatorio.'

        obra_social_id, obra_social_nombre = _resolve_obra_social(obras, request.form.get('obra_social_id'))
        producto_id = _resolve_producto_id(request.form.get('producto_id'))

        data = {
            'fecha': datetime.now(timezone.utc).isoformat(),
            'paciente_dni': (request.form.get('paciente_dni') or '').strip() or None,
            'nombre_paciente': nombre_paciente,
            'medico_nombre': (request.form.get('medico_nombre') or '').strip() or None,
            'medicamento_nombre': medicamento_nombre,
            'dosis': (request.form.get('dosis') or '').strip() or None,
            'obra_social_id': obra_social_id,
            'obra_social': obra_social_nombre,
            'producto_id': producto_id,
            'estado': (request.form.get('estado') or 'dispensada').strip(),
            'archivo_receta_url': (request.form.get('archivo_receta_url') or '').strip() or None,
        }

        if errors:
            for msg in errors.values():
                flash(msg, 'danger')
            return render_template(
                'recetas/form.html',
                item=request.form,
                mode='create',
                productos=productos,
                obras=obras,
                estados=ESTADOS,
                errors=errors,
            )

        try:
            db.table('recetas').insert(data).execute()
            flash('Receta registrada correctamente.', 'success')
            return redirect(url_for('recetas.list_view'))
        except Exception as exc:
            logger.exception('recetas.create failed')
            flash(f'Error al registrar receta: {exc}', 'danger')
            return render_template(
                'recetas/form.html',
                item=request.form,
                mode='create',
                productos=productos,
                obras=obras,
                estados=ESTADOS,
                errors=errors,
            )

    return render_template(
        'recetas/form.html',
        item={},
        mode='create',
        productos=productos,
        obras=obras,
        estados=ESTADOS,
        errors={},
    )


@bp.route('/<int:receta_id>')
def detail(receta_id: int) -> str:
    try:
        item = fetch_or_404('recetas', receta_id)
        producto = None
        if item.get('producto_id'):
            producto = safe_single('productos', item['producto_id'], select='id,nombre')
    except Exception as exc:
        logger.exception('recetas.detail failed')
        flash(f'Error al cargar receta: {exc}', 'danger')
        return redirect(url_for('recetas.list_view'))
    return render_template('recetas/detail.html', item=item, producto=producto)


@bp.route('/<int:receta_id>/editar', methods=['GET', 'POST'])
def update(receta_id: int) -> str:
    try:
        db = get_supabase()
        item = fetch_or_404('recetas', receta_id)
    except Exception as exc:
        logger.exception('recetas.update failed to load')
        flash(f'Error al cargar la receta: {exc}', 'danger')
        return redirect(url_for('recetas.list_view'))

    productos = _list_productos(db)
    obras = _list_obras_sociales(db)

    if request.method == 'GET':
        item['_errors'] = {}
        return render_template(
            'recetas/form.html',
            item=item,
            mode='edit',
            receta_id=receta_id,
            productos=productos,
            obras=obras,
            estados=ESTADOS,
            errors={},
        )

    obra_social_id, obra_social_nombre = _resolve_obra_social(obras, request.form.get('obra_social_id'))
    producto_id = _resolve_producto_id(request.form.get('producto_id'))

    data = {
        'paciente_dni': (request.form.get('paciente_dni') or '').strip() or None,
        'nombre_paciente': (request.form.get('nombre_paciente') or '').strip(),
        'medico_nombre': (request.form.get('medico_nombre') or '').strip() or None,
        'medicamento_nombre': (request.form.get('medicamento_nombre') or '').strip(),
        'dosis': (request.form.get('dosis') or '').strip() or None,
        'obra_social_id': obra_social_id,
        'obra_social': obra_social_nombre,
        'producto_id': producto_id,
        'estado': (request.form.get('estado') or 'dispensada').strip(),
        'archivo_receta_url': (request.form.get('archivo_receta_url') or '').strip() or None,
    }
    errors: dict[str, str] = {}
    if not data['nombre_paciente']:
        errors['nombre_paciente'] = 'El nombre del paciente es obligatorio.'
    if not data['medicamento_nombre']:
        errors['medicamento_nombre'] = 'El nombre del medicamento es obligatorio.'
    if errors:
        for msg in errors.values():
            flash(msg, 'danger')
        merged = {**item, **request.form}
        merged['_errors'] = errors
        return render_template(
            'recetas/form.html',
            item=merged,
            mode='edit',
            receta_id=receta_id,
            productos=productos,
            obras=obras,
            estados=ESTADOS,
            errors=errors,
        )

    try:
        db.table('recetas').update(data).eq('id', receta_id).execute()
        flash('Receta actualizada.', 'success')
        return redirect(url_for('recetas.detail', receta_id=receta_id))
    except Exception as exc:
        logger.exception('recetas.update failed')
        flash(f'Error al actualizar receta: {exc}', 'danger')
        merged = {**item, **request.form}
        merged['_errors'] = errors
        return render_template(
            'recetas/form.html',
            item=merged,
            mode='edit',
            receta_id=receta_id,
            productos=productos,
            obras=obras,
            estados=ESTADOS,
            errors=errors,
        )


@bp.route('/<int:receta_id>/eliminar', methods=['POST'])
def delete(receta_id: int) -> str:
    try:
        get_supabase().table('recetas').delete().eq('id', receta_id).execute()
        flash('Receta eliminada.', 'success')
    except Exception as exc:
        logger.exception('recetas.delete failed')
        flash(f'Error al eliminar receta: {exc}', 'danger')
    return redirect(url_for('recetas.list_view'))
