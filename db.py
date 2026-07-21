"""Supabase client singleton with lazy initialization."""
from __future__ import annotations

import os
from typing import Optional

try:
    from supabase import Client, create_client
except ImportError:  # pragma: no cover - allows syntax checking without supabase installed
    Client = object  # type: ignore[assignment,misc]
    def create_client(*_args, **_kwargs):  # type: ignore[no-redef]
        raise RuntimeError('supabase package is not installed. Run: pip install -r requirements.txt')


_client: Optional[Client] = None


def get_supabase() -> Client:
    """Return the singleton Supabase client, creating it on first use."""
    global _client
    if _client is None:
        url = os.environ.get('SUPABASE_URL')
        key = os.environ.get('SUPABASE_KEY')
        if not url or not key:
            raise RuntimeError(
                'SUPABASE_URL and SUPABASE_KEY must be set in the environment. '
                'Copy .env.example to .env and fill in the values.'
            )
        _client = create_client(url, key)
    return _client


def reset_client() -> None:
    """Reset the singleton (useful for tests)."""
    global _client
    _client = None