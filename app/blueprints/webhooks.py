"""Inbound webhooks — endpoints n8n (or any other caller) can POST to."""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from flask import Blueprint, jsonify, request

from db import get_supabase

bp = Blueprint('webhooks', __name__)
logger = logging.getLogger(__name__)


@bp.route('/registrar-alerta', methods=['POST'])
def registrar_alerta():
    """Insert a clientes_alerta row.

    JSON body: { "telefono": "...", "medicamento_nombre": "...", "nombre_paciente": "...?", "producto_id": int?, "notas": "..."? }
    """
    payload = request.get_json(silent=True) or {}
    telefono = (payload.get('telefono') or '').strip()
    medicamento_nombre = (payload.get('medicamento_nombre') or '').strip()
    nombre_paciente = (payload.get('nombre_paciente') or '').strip() or telefono
    notas = (payload.get('notas') or '').strip() or None
    producto_id = payload.get('producto_id')

    if not telefono or not medicamento_nombre:
        return jsonify({'ok': False, 'error': 'telefono y medicamento_nombre son obligatorios'}), 400

    data = {
        'telefono': telefono,
        'nombre_paciente': nombre_paciente,
        'medicamento_nombre': medicamento_nombre,
        'producto_id': int(producto_id) if producto_id else None,
        'fecha_solicitud': datetime.now(timezone.utc).isoformat(),
        'estado': 'pendiente',
        'notas': notas,
    }

    try:
        result = get_supabase().table('clientes_alerta').insert(data).execute()
        inserted = (result.data or [None])[0]
        return jsonify({'ok': True, 'id': inserted.get('id') if inserted else None}), 201
    except Exception as exc:
        logger.exception('webhook.registrar_alerta failed')
        return jsonify({'ok': False, 'error': str(exc)}), 500
