"""Unit tests for app/utils.py — formatters, stock status, type coercion."""

from __future__ import annotations

from datetime import date

from app.utils import (
    format_currency,
    format_date,
    format_datetime,
    stock_badge,
    stock_label,
    stock_status,
    to_bool,
    to_float,
    to_int,
)

# --- format_currency -----------------------------------------------------


def test_format_currency_none():
    assert format_currency(None) == '$0,00'


def test_format_currency_zero():
    assert format_currency(0) == '$0,00'


def test_format_currency_small():
    assert format_currency(1.5) == '$1,50'


def test_format_currency_thousands():
    assert format_currency(1234.5) == '$1.234,50'


def test_format_currency_millions():
    assert format_currency(1_500_000) == '$1.500.000,00'


def test_format_currency_decimal():
    from decimal import Decimal

    assert format_currency(Decimal('99.99')) == '$99,99'


def test_format_currency_invalid():
    assert format_currency('not-a-number') == '$0,00'


# --- format_date / format_datetime ---------------------------------------


def test_format_date_none():
    assert format_date(None) == ''


def test_format_date_date():
    assert format_date(date(2025, 1, 7)) == '07/01/2025'


def test_format_date_iso():
    assert format_date('2025-01-07') == '07/01/2025'


def test_format_date_iso_with_z():
    assert format_date('2025-01-07T00:00:00Z') == '07/01/2025'


def test_format_date_garbage_falls_back_to_str():
    assert format_date('totally-broken') == 'totally-broken'


def test_format_datetime_iso():
    assert format_datetime('2025-01-07T15:30:00Z') == '07/01/2025 15:30'


def test_format_datetime_date_only():
    # ISO dates without time component parse successfully and render the
    # default time 00:00 — the formatter is conservative by design.
    assert format_datetime('2025-01-07') == '07/01/2025 00:00'


# --- stock_status --------------------------------------------------------


def test_stock_status_sin_stock():
    assert stock_status(0, 10, 5) == 'SIN_STOCK'
    assert stock_status(-3, 10, 5) == 'SIN_STOCK'


def test_stock_status_critico():
    # stock <= punto_reorden → CRITICO (takes precedence over stock_minimo)
    assert stock_status(5, 10, 5) == 'CRITICO'
    assert stock_status(3, 10, 5) == 'CRITICO'


def test_stock_status_bajo():
    # stock_minimo=10, punto_reorden=3, stock=7 → BAJO (above reorden, at/below minimo)
    assert stock_status(7, 10, 3) == 'BAJO'


def test_stock_status_ok():
    assert stock_status(50, 10, 5) == 'OK'


def test_stock_status_invalid_inputs():
    # None values coerce to 0, so a totally-missing row is SIN_STOCK
    # (the conservative answer — "I don't know what stock you have, but it's not above zero").
    assert stock_status(None, None, None) == 'SIN_STOCK'
    # Truly non-numeric input still returns OK (the "we can't classify this" branch).
    assert stock_status('garbage', 'more', 'junk') == 'OK'


def test_stock_label_and_badge_consistency():
    for token in ('OK', 'BAJO', 'CRITICO', 'SIN_STOCK'):
        label = stock_label(token)
        badge = stock_badge(token)
        assert label in badge
        assert 'badge' in badge


# --- type coercion -------------------------------------------------------


def test_to_int_empty():
    assert to_int(None) == 0
    assert to_int('') == 0


def test_to_int_valid():
    assert to_int('42') == 42
    # Decimal strings like '3.7' raise int() and fall back to the default.
    assert to_int('3.7') == 0
    assert to_int('3.7', default=99) == 99


def test_to_int_invalid_falls_back():
    assert to_int('abc') == 0
    assert to_int('abc', default=99) == 99


def test_to_float_empty():
    assert to_float(None) == 0.0
    assert to_float('') == 0.0


def test_to_float_accepts_comma_decimal():
    assert to_float('3,14') == 3.14


def test_to_float_accepts_dot_decimal():
    assert to_float('3.14') == 3.14


def test_to_float_invalid():
    assert to_float('abc') == 0.0


def test_to_bool_truthy_strings():
    for value in ('1', 'true', 'on', 'yes', 'si', 'TRUE', 'On'):
        assert to_bool(value) is True


def test_to_bool_falsy():
    for value in ('0', 'false', 'off', 'no', '', None):
        assert to_bool(value) is False


def test_to_bool_passthrough():
    assert to_bool(True) is True
    assert to_bool(False) is False
