"""Configuración de desarrollo local (SQLite por defecto o PostgreSQL por variables de entorno)."""
import os
from .base import *  # noqa: F401,F403

DEBUG = True

DB_ENGINE = os.environ.get("DATABASE_ENGINE", "django.db.backends.sqlite3")

if DB_ENGINE == "django.db.backends.postgresql":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.environ.get("POSTGRES_DB", "el_maestro_cacaotero"),
            "USER": os.environ.get("POSTGRES_USER", "cacaotero"),
            "PASSWORD": os.environ.get("POSTGRES_PASSWORD", "cacaotero_pass"),
            "HOST": os.environ.get("POSTGRES_HOST", "localhost"),
            "PORT": os.environ.get("POSTGRES_PORT", "5432"),
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / os.environ.get("DATABASE_NAME", "db.sqlite3"),
        }
    }
