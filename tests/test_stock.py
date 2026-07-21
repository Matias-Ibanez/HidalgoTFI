"""Unit tests for stock transition classification and webhook payload shape."""

from __future__ import annotations

from app.services.stock import _classify_transition


# _classify_transition(old, new) → webhook status token | None
def test_idempotent_transitions_are_silent():
    assert _classify_transition('OK', 'OK') is None
    assert _classify_transition('BAJO', 'BAJO') is None
    assert _classify_transition('CRITICO', 'CRITICO') is None
    assert _classify_transition('SIN_STOCK', 'SIN_STOCK') is None


def test_ok_to_bajo_fires():
    assert _classify_transition('OK', 'BAJO') == 'BAJO'


def test_ok_to_critico_fires():
    assert _classify_transition('OK', 'CRITICO') == 'CRITICO'


def test_ok_to_sin_stock_fires():
    assert _classify_transition('OK', 'SIN_STOCK') == 'SIN STOCK'


def test_bajo_to_critico_fires():
    assert _classify_transition('BAJO', 'CRITICO') == 'CRITICO'


def test_bajo_to_sin_stock_fires():
    assert _classify_transition('BAJO', 'SIN_STOCK') == 'SIN STOCK'


def test_critico_to_sin_stock_fires():
    assert _classify_transition('CRITICO', 'SIN_STOCK') == 'SIN STOCK'


def test_recovery_fires():
    assert _classify_transition('BAJO', 'OK') == 'RECUPERADO'
    assert _classify_transition('CRITICO', 'OK') == 'RECUPERADO'
    assert _classify_transition('SIN_STOCK', 'OK') == 'RECUPERADO'


def test_unrelated_transitions_are_silent():
    # De-escalation that skips OK shouldn't pretend to be a recovery.
    assert _classify_transition('SIN_STOCK', 'BAJO') is None
    assert _classify_transition('SIN_STOCK', 'CRITICO') is None
    assert _classify_transition('CRITICO', 'BAJO') is None
