"""Expansão de repetições (RRULE) preservando o horário de parede no fuso do evento."""

from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import date, datetime, time

from dateutil.rrule import rrulestr

from struturaai.core.tasks.when import from_utc, to_utc_iso, zone

MAX_OCCURRENCES = 750        # por consulta
MAX_SCAN = 20000             # proteção contra regras diárias muito antigas


def normalize_rrule(rrule: str | None) -> str | None:
    """Aceita com ou sem o prefixo 'RRULE:' e recusa regra inválida."""
    if not rrule or not rrule.strip():
        return None
    rule = rrule.strip().upper().removeprefix("RRULE:")
    if not re.match(r"^FREQ=(DAILY|WEEKLY|MONTHLY|YEARLY)(;|$)", rule):
        raise ValueError("repetição inválida")
    try:
        _rule(rule, datetime(2026, 1, 1, 9, 0), "UTC")
    except (ValueError, TypeError) as exc:
        raise ValueError("repetição inválida") from exc
    return rule


def _rule(rrule: str, dtstart: datetime, tz: str):
    def until(m: re.Match) -> str:
        raw = m.group(1)
        if len(raw) == 8:
            return f"UNTIL={raw}T235959"
        if raw.endswith("Z"):
            moment = datetime.strptime(raw, "%Y%m%dT%H%M%SZ").replace(tzinfo=zone("UTC"))
            return "UNTIL=" + moment.astimezone(zone(tz)).strftime("%Y%m%dT%H%M%S")
        return m.group(0)

    return rrulestr(re.sub(r"UNTIL=([0-9TZ]+)", until, rrule), dtstart=dtstart)


def occurrence_key(moment: datetime, all_day: bool) -> str:
    return moment.date().isoformat() if all_day else to_utc_iso(moment)


def _local_start(starts_at: str, all_day: bool, tz: str) -> datetime:
    if all_day:
        return datetime.combine(date.fromisoformat(starts_at), time())
    return from_utc(starts_at, tz).replace(tzinfo=None)


def starts(starts_at: str, all_day: bool, tz: str, rrule: str | None,
           exdates: list[str] | None = None) -> Iterator[tuple[str, datetime]]:
    """(chave da ocorrência, início local com fuso) em ordem. A chave identifica a ocorrência (EXDATE)."""
    first = _local_start(starts_at, all_day, tz)
    z = zone(tz)
    if not rrule:
        yield starts_at, first.replace(tzinfo=z)
        return
    skip = set(exdates or [])
    for i, naive in enumerate(_rule(rrule, first, tz)):
        if i >= MAX_SCAN:
            return
        moment = naive.replace(tzinfo=z)
        key = occurrence_key(moment, all_day)
        if key not in skip:
            yield key, moment


def expand(starts_at: str, ends_at: str, all_day: bool, tz: str, rrule: str | None, exdates: list[str],
           window_start: datetime, window_end: datetime) -> list[tuple[str, datetime, datetime]]:
    """Ocorrências que se sobrepõem à janela [window_start, window_end): (chave, início, fim)."""
    z = zone(tz)
    first = _local_start(starts_at, all_day, tz)
    last = _local_start(ends_at, all_day, tz)
    duration = last - first
    if all_day:
        # datas sem horário: comparadas no fuso da janela (o dia do calendário de quem está olhando)
        z = window_start.tzinfo or z
    out: list[tuple[str, datetime, datetime]] = []
    for key, moment in starts(starts_at, all_day, tz, rrule, exdates):
        if all_day:
            moment = moment.replace(tzinfo=z)
        end = (moment.replace(tzinfo=None) + duration).replace(tzinfo=moment.tzinfo)
        if moment >= window_end:
            break
        if end > window_start or (duration.total_seconds() == 0 and moment >= window_start):
            out.append((key, moment, end))
            if len(out) >= MAX_OCCURRENCES:
                break
    return out
