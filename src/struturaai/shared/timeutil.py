from __future__ import annotations

from datetime import UTC, datetime


def utc_now() -> datetime:
    return datetime.now(UTC)


def utc_now_iso() -> str:
    """Instante atual em UTC, ISO 8601 com milissegundos (ordenável como texto)."""
    return utc_now().isoformat(timespec="milliseconds").replace("+00:00", "Z")
