"""Conversões entre o que é guardado (UTC ou data) e o horário local, e rótulos em português."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta, tzinfo
from zoneinfo import ZoneInfo

from struturaai.shared.timeutil import local_tz_name

WD_SHORT = ("seg", "ter", "qua", "qui", "sex", "sáb", "dom")
WD_LONG = ("segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo")
MONTH_NAMES = ("janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro",
               "outubro", "novembro", "dezembro")


def zone(name: str | None = None) -> tzinfo:
    try:
        return ZoneInfo(name or local_tz_name())
    except Exception:  # noqa: BLE001
        return UTC


def to_utc_iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def combine_utc(day: date, at: time, tz: str | None = None) -> str:
    return to_utc_iso(datetime.combine(day, at, zone(tz)))


def from_utc(value: str, tz: str | None = None) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(zone(tz))


def day_label(day: date, today: date) -> str:
    delta = (day - today).days
    if delta == 0:
        return "Hoje"
    if delta == 1:
        return "Amanhã"
    if delta == -1:
        return "Ontem"
    if 1 < delta < 7:
        return WD_LONG[day.weekday()].split("-")[0].capitalize()
    base = f"{WD_SHORT[day.weekday()]}, {day:%d/%m}"
    return base if day.year == today.year else f"{base}/{day.year}"


def rrule_label(rrule: str | None) -> str:
    if not rrule:
        return ""
    parts = dict(p.split("=", 1) for p in rrule.removeprefix("RRULE:").split(";") if "=" in p)
    freq, interval = parts.get("FREQ", ""), int(parts.get("INTERVAL", "1"))
    names = {"MO": "seg", "TU": "ter", "WE": "qua", "TH": "qui", "FR": "sex", "SA": "sáb", "SU": "dom"}
    if freq == "DAILY":
        text = "Todo dia" if interval == 1 else f"A cada {interval} dias"
    elif freq == "WEEKLY":
        days = [names.get(d, d) for d in parts.get("BYDAY", "").split(",") if d]
        if days == ["seg", "ter", "qua", "qui", "sex"] and interval == 1:
            return "Dias úteis"
        text = "Toda semana" if interval == 1 else f"A cada {interval} semanas"
        if days:
            text += " (" + ", ".join(days) + ")"
    elif freq == "MONTHLY":
        text = "Todo mês" if interval == 1 else f"A cada {interval} meses"
        if parts.get("BYMONTHDAY"):
            text += f" (dia {parts['BYMONTHDAY']})"
    elif freq == "YEARLY":
        text = "Todo ano" if interval == 1 else f"A cada {interval} anos"
    else:
        return "Repete"
    return text


def day_bounds_utc(first: date, last: date, tz: str | None = None) -> tuple[datetime, datetime]:
    """[início do primeiro dia local, início do dia seguinte ao último), como instantes."""
    z = zone(tz)
    return datetime.combine(first, time(), z), datetime.combine(last + timedelta(days=1), time(), z)
