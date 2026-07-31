"""Test that ventas.create auto-fills the farmaceutico field from the session."""

from __future__ import annotations

from unittest.mock import MagicMock


def _stub_supabase():
    """Bare MagicMock — we only assert on the ventas insert call.

    Pre-configures the safe_single chain so the stock check passes
    (current_stock=100, plenty of stock for the small quantities tested).
    """
    db = MagicMock()
    # ventas.insert().execute() → [{'id': 1}]
    db.table.return_value.insert.return_value.execute.return_value.data = [{'id': 1}]
    # safe_single('productos', ...) chain: table → select → eq → single → execute
    db.table.return_value.select.return_value.eq.return_value.single.return_value.execute.return_value.data = {
        'id': 99,
        'nombre': 'Ibuprofeno',
        'stock_actual': 100,
        'stock_minimo': 5,
        'punto_reorden': 3,
    }
    return db


def _patch_supabase(monkeypatch, db):
    """Patch every get_supabase entry point used in the create flow."""
    monkeypatch.setattr('db.get_supabase', lambda: db)
    monkeypatch.setattr('app.blueprints.ventas.get_supabase', lambda: db)
    monkeypatch.setattr('app.errors.get_supabase', lambda: db)


def test_ventas_create_autofills_farmaceutico_from_session(client, monkeypatch):
    from app.blueprints.auth import FARMACIA_TFI_PASSWORD

    monkeypatch.setenv('FARMACIA_USERS', 'Lucia,Mati,Carla')
    db = _stub_supabase()
    _patch_supabase(monkeypatch, db)

    monkeypatch.setattr('app.blueprints.ventas.notify_venta', lambda *a, **kw: None)
    monkeypatch.setattr('app.blueprints.ventas.check_and_notify_transition', lambda **kw: None)

    client.post('/login', data={'username': 'Lucia', 'password': FARMACIA_TFI_PASSWORD})

    resp = client.post(
        '/ventas/nuevo',
        data={
            'producto_id': '99',
            'cantidad': '2',
            'precio_unitario': '150',
            'metodo_pago': 'Efectivo',
        },
        follow_redirects=False,
    )
    assert resp.status_code == 302, resp.data

    insert = db.table.return_value.insert
    insert.assert_called_once()
    insert_args = insert.call_args.args[0]
    assert insert_args['farmaceutico'] == 'Lucia'
    assert insert_args['cantidad'] == 2
    assert insert_args['precio_unitario'] == 150.0
    assert insert_args['metodo_pago'] == 'Efectivo'
    assert insert_args['estado'] == 'completada'


def test_ventas_create_uses_explicit_farmaceutico_if_submitted(client, monkeypatch):
    """A senior operator can register a sale on behalf of someone else."""
    from app.blueprints.auth import FARMACIA_TFI_PASSWORD

    monkeypatch.setenv('FARMACIA_USERS', 'Lucia,Mati,Carla')
    db = _stub_supabase()
    _patch_supabase(monkeypatch, db)

    monkeypatch.setattr('app.blueprints.ventas.notify_venta', lambda *a, **kw: None)
    monkeypatch.setattr('app.blueprints.ventas.check_and_notify_transition', lambda **kw: None)

    client.post('/login', data={'username': 'Lucia', 'password': FARMACIA_TFI_PASSWORD})

    client.post(
        '/ventas/nuevo',
        data={
            'producto_id': '99',
            'cantidad': '1',
            'precio_unitario': '100',
            'metodo_pago': 'Efectivo',
            'farmaceutico': 'Mati',
        },
        follow_redirects=False,
    )

    insert_args = db.table.return_value.insert.call_args.args[0]
    assert insert_args['farmaceutico'] == 'Mati'
