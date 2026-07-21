"""Tests that exercise the productos create flow without touching Supabase.

These tests use a stub Supabase client to confirm the bugs that produced 500
responses are gone:
- non-integer ``proveedor_id`` is caught (no ValueError crash)
- the proveedores list is re-fetched on validation error so the form keeps
  working after a failed POST
- a Supabase error is mapped to a Spanish flash message instead of bubbling
"""

from __future__ import annotations

from unittest.mock import MagicMock


class _StubResp:
    def __init__(self, data=None, count=None):
        self.data = data
        self.count = count


def _build_stub_supabase(insert_raises: Exception | None = None, proveedores: list[dict] | None = None):
    """Return a MagicMock shaped like a Supabase client for the create flow."""
    db = MagicMock()
    proveedores = proveedores or [{'id': 1, 'nombre': 'Bayer'}, {'id': 2, 'nombre': 'Roemmers'}]

    # _list_proveedores does db.table('proveedores').select(...).eq('activo', True).order('nombre').execute()
    proveedores_query = MagicMock()
    proveedores_query.eq.return_value.order.return_value.execute.return_value = _StubResp(data=proveedores)

    # Insert is the only thing we want to control
    insert_query = MagicMock()
    if insert_raises is not None:
        insert_query.execute.side_effect = insert_raises
    else:
        insert_query.execute.return_value = _StubResp(data=[{'id': 99}])

    table = MagicMock()
    table.select.return_value = proveedores_query
    table.insert.return_value = insert_query

    db.table.return_value = table
    return db


def _patch_supabase(monkeypatch, db):

    monkeypatch.setattr('app.blueprints.productos.get_supabase', lambda: db)


def test_create_get_renders_form(client, monkeypatch):
    _patch_supabase(monkeypatch, _build_stub_supabase())
    resp = client.get('/productos/nuevo')
    assert resp.status_code == 200
    assert b'Nuevo producto' in resp.data
    assert b'Bayer' in resp.data  # proveedor should be in the dropdown


def test_create_post_with_invalid_provided_id_does_not_500(client, monkeypatch):
    """Regression: previously int(proveedor_raw) on a non-numeric value raised ValueError → 500."""
    _patch_supabase(monkeypatch, _build_stub_supabase())
    resp = client.post(
        '/productos/nuevo',
        data={
            'nombre': 'Ibuprofeno 400',
            'proveedor_id': 'not-a-number',
            'stock_actual': '10',
            'stock_minimo': '5',
            'punto_reorden': '3',
            'precio_compra': '100',
            'precio_venta': '250',
        },
    )
    assert resp.status_code == 200, resp.data
    # Form should still be usable: proveedores list re-fetched, error shown
    assert b'Bayer' in resp.data
    assert b'Proveedor inv\xc3\xa1lido' in resp.data or b'Proveedor inv' in resp.data


def test_create_post_happy_path_redirects(client, monkeypatch):
    _patch_supabase(monkeypatch, _build_stub_supabase())
    resp = client.post(
        '/productos/nuevo',
        data={
            'nombre': 'Ibuprofeno 400',
            'proveedor_id': '1',
            'stock_actual': '10',
            'stock_minimo': '5',
            'punto_reorden': '3',
            'precio_compra': '100',
            'precio_venta': '250',
            'activo': 'on',
        },
        follow_redirects=False,
    )
    assert resp.status_code == 302, resp.data
    assert b'/productos' in resp.data or '/productos' in resp.headers['Location']


def test_create_post_db_error_shows_friendly_flash(client, monkeypatch):
    _patch_supabase(
        monkeypatch,
        _build_stub_supabase(insert_raises=Exception('duplicate key value violates unique constraint')),
    )
    resp = client.post(
        '/productos/nuevo',
        data={
            'nombre': 'Duplicado',
            'proveedor_id': '1',
            'stock_actual': '10',
            'precio_compra': '1',
            'precio_venta': '2',
        },
    )
    assert resp.status_code == 200, resp.data
    assert b'Ya existe un registro' in resp.data


def test_create_post_missing_nombre_shows_validation_error(client, monkeypatch):
    _patch_supabase(monkeypatch, _build_stub_supabase())
    resp = client.post(
        '/productos/nuevo',
        data={'nombre': '', 'stock_actual': '5'},
    )
    assert resp.status_code == 200, resp.data
    assert b'Nombre' in resp.data
    assert b'obligatorio' in resp.data or b'requerido' in resp.data


def test_create_post_rejects_negative_precio(client, monkeypatch):
    _patch_supabase(monkeypatch, _build_stub_supabase())
    resp = client.post(
        '/productos/nuevo',
        data={'nombre': 'X', 'precio_venta': '-5', 'precio_compra': '1'},
    )
    assert resp.status_code == 200, resp.data
    assert b'negativos' in resp.data or b'negativo' in resp.data
