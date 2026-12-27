import os
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlsplit

BASE_DIR = Path(__file__).resolve().parent.parent

ENGINES = {
    "sqlite": "django.db.backends.sqlite3",
    "postgres": "django.db.backends.postgresql",
    "postgresql": "django.db.backends.postgresql",
}


def database_from_env(env=os.environ):
    """DATABASE_URL wins; otherwise DJANGO_DB=sqlite|postgres (default sqlite)."""
    if url := env.get("DATABASE_URL"):
        return _from_url(url)
    name = env.get("DJANGO_DB", "sqlite")
    if name not in ENGINES:
        raise ValueError(f"DJANGO_DB must be 'sqlite' or 'postgres', not {name!r}.")
    if name == "sqlite":
        return {"ENGINE": ENGINES[name], "NAME": BASE_DIR / "db.sqlite3"}
    return {
        "ENGINE": ENGINES[name],
        "NAME": env.get("PGDATABASE", "cursorpages"),
        "USER": env.get("PGUSER", "cursorpages"),
        "PASSWORD": env.get("PGPASSWORD", "cursorpages"),
        "HOST": env.get("PGHOST", "localhost"),
        "PORT": env.get("PGPORT", "5432"),
    }


def _from_url(url):
    parts = urlsplit(url)
    if parts.scheme not in ENGINES:
        raise ValueError(f"Unsupported DATABASE_URL scheme {parts.scheme!r}.")
    # sqlite:///relative.db and sqlite:////absolute.db
    name = unquote(parts.path.removeprefix("/"))
    if parts.scheme == "sqlite":
        return {"ENGINE": ENGINES["sqlite"], "NAME": name or ":memory:"}
    return {
        "ENGINE": ENGINES[parts.scheme],
        "NAME": name,
        "USER": unquote(parts.username or ""),
        "PASSWORD": unquote(parts.password or ""),
        "HOST": parts.hostname or "",
        "PORT": str(parts.port or ""),
        "OPTIONS": dict(parse_qsl(parts.query)),
    }
