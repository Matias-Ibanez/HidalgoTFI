"""Tests for the per-user /ventas/mias view and ranking aggregation."""

from __future__ import annotations

from unittest.mock import MagicMock

from app.blueprints.reportes import _aggregate_por_vendedor


class _StubResp:
    def __init__(self, data=None, count=None):
        self.data = data
        self.count = count


def _login(client, name: str = 'Lucia'):
    """Helper: authenticate the test client with the hardcoded password."""
    from app.blueprints.auth import FARMACIA_TFI_PASSWORD

    resp = client.post('/login', data={'username': name, 'password': FARMACIA_TFI_PASSWORD})
    return resp


def _stub_supabase_ventas(rows):
    db = MagicMock()
    query = MagicMock()
    query.eq.return_value.order.return_value.range.return_value.execute.return_value = _StubResp(
        data=rows, count=len(rows)
    )
    db.table.return_value.select.return_value = query
    return db


def test_mias_requires_login(client):
    resp = client.get('/ventas/mias', follow_redirects=False)
    assert resp.status_code == 302
    assert '/login' in resp.headers['Location']


def test_mias_returns_only_my_sales(client, monkeypatch):
    monkeypatch.setenv('FARMACIA_USERS', 'Lucia,Mati,Carla')
    rows = [
        {
            'id': 1,
            'producto_id': 10,
            'cantidad': 2,
            'precio_unitario': 100,
            'fecha': '2026-07-21T10:00:00',
            'metodo_pago': 'Efectivo',
            'obra_social': 'Particular',
            'farmaceutico': 'Lucia',
        },
        {
            'id': 2,
            'producto_id': 10,
            'cantidad': 1,
            'precio_unitario': 100,
            'fecha': '2026-07-21T11:00:00',
            'metodo_pago': 'Tarjeta',
            'obra_social': 'OSDE',
            'farmaceutico': 'Lucia',
        },
    ]
    db = _stub_supabase_ventas(rows)
    monkeypatch.setattr('app.blueprints.ventas.get_supabase', lambda: db)
    # Product-name enrichment
    db.table.return_value.select.return_value.in_.return_value.execute.return_value = _StubResp(
        data=[{'id': 10, 'nombre': 'Ibuprofeno'}]
    )

    _login(client, 'Lucia')
    resp = client.get('/ventas/mias')
    assert resp.status_code == 200
    assert b'Mis ventas' in resp.data
    assert b'Lucia' in resp.data
    assert b'Ibuprofeno' in resp.data
    # Per-row totals: row1 = $200,00 (2*100), row2 = $100,00 (1*100)
    assert b'$200,00' in resp.data
    assert b'$100,00' in resp.data


def test_mias_filters_by_current_user_query(client, monkeypatch):
    """Confirm the Supabase call passes .eq('farmaceutico', current_user)."""
    monkeypatch.setenv('FARMACIA_USERS', 'Lucia,Mati,Carla')
    db = _stub_supabase_ventas([])
    monkeypatch.setattr('app.blueprints.ventas.get_supabase', lambda: db)
    _login(client, 'Mati')
    client.get('/ventas/mias')
    # The chain should include .eq('farmaceutico', 'Mati')
    eq_calls = db.table.return_value.select.return_value.eq.call_args_list
    assert any(call.args[:2] == ('farmaceutico', 'Mati') for call in eq_calls), eq_calls


# --- ranking ---------------------------------------------------------------


def test_aggregate_groups_by_farmaceutico_and_ranks_by_total():
    rows = [
        {'farmaceutico': 'Lucia', 'cantidad': 2, 'precio_unitario': 100},
        {'farmaceutico': 'Lucia', 'cantidad': 1, 'precio_unitario': 50},
        {'farmaceutico': 'Mati', 'cantidad': 5, 'precio_unitario': 30},
        {'farmaceutico': 'Carla', 'cantidad': 3, 'precio_unitario': 200},
        {'farmaceutico': None, 'cantidad': 1, 'precio_unitario': 100},
    ]
    ranking = _aggregate_por_vendedor(rows)
    assert [r['name'] for r in ranking] == ['Carla', 'Lucia', 'Mati', '— Sin asignar —']
    carla = ranking[0]
    assert carla['count'] == 1
    assert carla['units'] == 3
    assert carla['total'] == 600.0
    assert carla['avg'] == 600.0
    lucia = ranking[1]
    assert lucia['count'] == 2
    assert lucia['units'] == 3
    assert lucia['total'] == 250.0
    assert lucia['avg'] == 125.0


def test_aggregate_handles_empty_input():
    assert _aggregate_por_vendedor([]) == []


def test_reportes_vendedores_renders_podium(client, monkeypatch):
    monkeypatch.setenv('FARMACIA_USERS', 'Lucia,Mati,Carla')
    db = MagicMock()
    db.table.return_value.select.return_value.gte.return_value.execute.return_value = _StubResp(
        data=[
            {'farmaceutico': 'Lucia', 'cantidad': 2, 'precio_unitario': 100},
            {'farmaceutico': 'Mati', 'cantidad': 5, 'precio_unitario': 50},
            {'farmaceutico': 'Carla', 'cantidad': 1, 'precio_unitario': 1000},
        ]
    )
    monkeypatch.setattr('app.blueprints.reportes.get_supabase', lambda: db)
    _login(client, 'Lucia')
    resp = client.get('/reportes/vendedores')
    assert resp.status_code == 200
    assert b'Ranking de vendedores' in resp.data
    # Carla has the highest total (1000) → rank 1
    assert b'rank-1' in resp.data
    # All three names should appear
    for name in ('Lucia', 'Mati', 'Carla'):
        assert name.encode() in resp.data


def test_reportes_vendedores_respects_window_param(client, monkeypatch):
    monkeypatch.setenv('FARMACIA_USERS', 'Lucia,Mati,Carla')
    db = MagicMock()
    db.table.return_value.select.return_value.gte.return_value.execute.return_value = _StubResp(data=[])
    monkeypatch.setattr('app.blueprints.reportes.get_supabase', lambda: db)
    _login(client, 'Lucia')
    resp = client.get('/reportes/vendedores?dias=7')
    assert resp.status_code == 200
    gte_calls = db.table.return_value.select.return_value.gte.call_args_list
    assert gte_calls, 'expected .gte(...) to be called'
    # The window is 7 days, so .gte('fecha', today-6days)
    from datetime import date, timedelta

    expected = (date.today() - timedelta(days=6)).isoformat()
    assert gte_calls[0].args[1].startswith(expected)
