"""Reusable formatters and helpers used across templates and routes."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

PAGE_SIZE_DEFAULT: int = 50


def format_currency(value: float | int | Decimal | None) -> str:
    """Format a number as ARS currency: $1.234,50."""
    if value is None:
        return '$0,00'
    try:
        amount = float(value)
    except (TypeError, ValueError):
        return '$0,00'
    formatted = f'{amount:,.2f}'
    formatted = formatted.replace(',', 'X').replace('.', ',').replace('X', '.')
    return f'${formatted}'


def format_date(value: Any, fmt: str = '%d/%m/%Y') -> str:
    """Format a date or datetime value as a string. Empty string on invalid input."""
    if value is None or value == '':
        return ''
    if isinstance(value, (date, datetime)):
        return value.strftime(fmt)
    try:
        return datetime.fromisoformat(str(value).replace('Z', '+00:00')).strftime(fmt)
    except (TypeError, ValueError):
        return str(value)


def format_datetime(value: Any, fmt: str = '%d/%m/%Y %H:%M') -> str:
    """Format a timestamp; falls back to date-only if no time portion."""
    if value is None or value == '':
        return ''
    if isinstance(value, datetime):
        return value.strftime(fmt)
    raw = str(value)
    for candidate in (fmt, '%d/%m/%Y'):
        try:
            return datetime.fromisoformat(raw.replace('Z', '+00:00')).strftime(candidate)
        except (TypeError, ValueError):
            continue
    return raw


# ---------------------------------------------------------------------------
# Stock status tokens vs labels.
#
# Internal token  ->  User-facing label
# ----------------    -----------------------------------
# 'OK'               'OK'
# 'BAJO'             'BAJO'
# 'CRITICO'          'CRÍTICO'
# 'SIN_STOCK'        'SIN STOCK'   (space, never underscore, in UI strings)
#
# `stock_status()` returns the underscored internal token. `stock_label()`
# and `stock_badge()` translate that token to the space-formatted label for
# display. Anywhere user-facing, prefer `stock_label()` / `stock_badge()` over
# the raw token. (The label list in dashboard.py mirrors this mapping; the
# lookup keys keep underscores on purpose so `dict.get()` never silently
# misses.)
# ---------------------------------------------------------------------------

# Severity gradient (worst -> best):
#   SIN_STOCK (red) > CRITICO (orange) > BAJO (yellow) > OK (green)
# CRITICO uses the custom `.bg-warning-strong` class defined in app.css
# (Bootstrap has no orange semantic variant).
STOCK_BADGE_CLASSES: dict[str, str] = {
    'OK': 'bg-success text-white',
    'BAJO': 'bg-warning text-dark',
    'CRITICO': 'bg-warning-strong text-white',
    'SIN_STOCK': 'bg-danger text-white',
}


def stock_status(stock_actual: int, stock_minimo: int, punto_reorden: int) -> str:
    """Return a stock status token: 'OK', 'BAJO', 'CRITICO', or 'SIN_STOCK'."""
    try:
        actual = int(stock_actual or 0)
        minimo = int(stock_minimo or 0)
        reorden = int(punto_reorden or 0)
    except (TypeError, ValueError):
        return 'OK'

    if actual <= 0:
        return 'SIN_STOCK'
    if actual <= reorden:
        return 'CRITICO'
    if actual <= minimo:
        return 'BAJO'
    return 'OK'


STOCK_LABELS: dict[str, str] = {
    'OK': 'OK',
    'BAJO': 'BAJO',
    'CRITICO': 'CRÍTICO',
    'SIN_STOCK': 'SIN STOCK',
}


def stock_label(status: str) -> str:
    """Human-readable Spanish label for a stock status token."""
    return STOCK_LABELS.get(status, status)


def stock_badge(status: str) -> str:
    """Return a Bootstrap badge HTML string for a stock status token."""
    label = stock_label(status)
    css = STOCK_BADGE_CLASSES.get(status, 'bg-secondary text-white')
    return f'<span class="badge {css}">{label}</span>'


def to_int(value: Any, default: int = 0) -> int:
    """Best-effort conversion of form data to int."""
    if value in (None, ''):
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def to_float(value: Any, default: float = 0.0) -> float:
    """Best-effort conversion of form data to float."""
    if value in (None, ''):
        return default
    try:
        return float(str(value).replace(',', '.'))
    except (TypeError, ValueError):
        return default


def to_bool(value: Any, default: bool = False) -> bool:
    """Treat 'on', 'true', '1', True, 1 as True.

    ``default`` is returned when ``value`` is missing or empty (the field wasn't
    submitted in the form). For checkbox-style fields where you want the value
    to default to ``True`` when unchecked, pass ``default=True``.
    """
    if isinstance(value, bool):
        return value
    if value is None or value == '':
        return default
    return str(value).lower() in ('1', 'true', 'on', 'yes', 'si')


def safe_get(d: Any, *keys: str, default: Any = None) -> Any:
    """Safe nested-dict lookup for templates."""
    for key in keys:
        if not isinstance(d, dict):
            return default
        d = d.get(key)
        if d is None:
            return default
    return d
