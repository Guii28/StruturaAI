from __future__ import annotations

from datetime import UTC, datetime


def utc_now() -> datetime:
    return datetime.now(UTC)


def utc_now_iso() -> str:
    """Instante atual em UTC, ISO 8601 com milissegundos (ordenável como texto)."""
    return utc_now().isoformat(timespec="milliseconds").replace("+00:00", "Z")


WEEKDAYS_PT = ("segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo")


def local_tz_name() -> str:
    """Fuso IANA do Windows (ex.: America/Sao_Paulo)."""
    try:
        from tzlocal import get_localzone_name

        return get_localzone_name() or "UTC"
    except Exception:  # noqa: BLE001
        return "UTC"


def local_now() -> datetime:
    from zoneinfo import ZoneInfo

    try:
        return datetime.now(ZoneInfo(local_tz_name()))
    except Exception:  # noqa: BLE001
        return datetime.now().astimezone()


def describe_now_pt(now: datetime | None = None) -> str:
    """Ex.: 'segunda-feira, 07/12/2026, 17:06 (America/Sao_Paulo)'."""
    now = now or local_now()
    return f"{WEEKDAYS_PT[now.weekday()]}, {now:%d/%m/%Y, %H:%M} ({local_tz_name()})"
