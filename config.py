"""Application configuration loaded from environment variables."""

import os

from dotenv import load_dotenv

load_dotenv()


class Config:
    """Centralized configuration. Values are read from the environment."""

    SUPABASE_URL: str = os.getenv('SUPABASE_URL', '')
    SUPABASE_KEY: str = os.getenv('SUPABASE_KEY', '')

    SECRET_KEY: str = os.getenv('FLASK_SECRET_KEY', 'dev-insecure-change-me')

    DEBUG: bool = os.getenv('FLASK_DEBUG', 'false').lower() in ('1', 'true', 'yes')

    N8N_WEBHOOK_STOCK_URL: str = os.getenv('N8N_WEBHOOK_STOCK_URL', '')

    PAGE_SIZE: int = 50

    @classmethod
    def validate(cls) -> None:
        """Raise if required Supabase credentials are missing."""
        missing = [name for name in ('SUPABASE_URL', 'SUPABASE_KEY') if not getattr(cls, name)]
        if missing:
            raise RuntimeError(
                f'Missing required environment variables: {", ".join(missing)}. '
                'Copy .env.example to .env and fill in the values.'
            )
