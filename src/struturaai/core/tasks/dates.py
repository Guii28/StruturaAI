"""Datas, horários e repetições em português, resolvidos por código (nunca pelo modelo).

`parse(texto, agora)` encontra a expressão de data dentro de uma frase ("ligar para o Deivis amanhã às 14h")
e devolve a data local, o horário (se houver), a repetição (RRULE) e o texto sem a expressão.

Convenções:
- dia da semana sozinho = próxima ocorrência, contando hoje; "próxima sexta" e "sexta que vem" = depois de hoje;
- "dia 5" e "05/03" sem ano = a próxima vez que essa data acontece;
- "semana que vem" = a próxima segunda-feira; "fim da semana" = sexta; "fim de semana" = sábado;
- horário sem data = hoje (ou amanhã, se o horário já passou).
"""

from __future__ import annotations

import calendar
import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from dateutil.rrule import rrulestr

from struturaai.shared.timeutil import local_now

WEEKDAYS = {"segunda": 0, "terca": 1, "quarta": 2, "quinta": 3, "sexta": 4, "sabado": 5, "domingo": 6}
BYDAY = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
MONTHS = {"janeiro": 1, "fevereiro": 2, "marco": 3, "abril": 4, "maio": 5, "junho": 6, "julho": 7, "agosto": 8,
          "setembro": 9, "outubro": 10, "novembro": 11, "dezembro": 12}
NUMBERS = {"um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5, "seis": 6, "sete": 7,
           "oito": 8, "nove": 9, "dez": 10, "onze": 11, "doze": 12, "quinze": 15, "vinte": 20, "trinta": 30}

_NUM = r"(\d{1,3}|" + "|".join(NUMBERS) + r")"
_WD = r"(segunda|terca|quarta|quinta|sexta|sabado|domingo)"
_WDS = r"(?:segundas?|tercas?|quartas?|quintas?|sextas?|sabados?|domingos?)(?:[- ]feiras?)?"
_MONTH_NAMES = "|".join(MONTHS)
_MONTH = f"({_MONTH_NAMES})"
_PREP = r"(?:(?:ate|para|pra|pro|no|na|em|ao|a|neste|nesta|nesse|nessa|este|esta|esse|essa|o|dia)\s+)*"


@dataclass
class Parsed:
    day: date | None = None
    at: time | None = None
    end: time | None = None
    rrule: str | None = None
    rest: str = ""                 # texto sem a expressão de data
    explicit_day: bool = False     # o texto citou uma data (não só horário ou repetição)

    @property
    def found(self) -> bool:
        return self.day is not None


def _fold(text: str) -> str:
    """Minúsculas e sem acento, mantendo o mesmo número de caracteres (as posições valem no original)."""
    out = []
    for ch in text:
        base = unicodedata.normalize("NFD", ch)[0].lower()
        out.append(base if len(base) == 1 else ch)
    return "".join(out)


def _num(s: str) -> int:
    return int(s) if s.isdigit() else NUMBERS[s]


def add_months(d: date, months: int) -> date:
    y, m = divmod(d.month - 1 + months, 12)
    y, m = d.year + y, m + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def next_weekday(today: date, weekday: int, *, strictly: bool = False) -> date:
    delta = (weekday - today.weekday()) % 7
    if delta == 0 and strictly:
        delta = 7
    return today + timedelta(days=delta)


def _safe_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _upcoming(today: date, month: int, day: int) -> date | None:
    for year in range(today.year, today.year + 9):      # 29/02 espera o próximo ano bissexto
        d = _safe_date(year, month, day)
        if d and d >= today:
            return d
    return None


def _day_of_month(today: date, day: int) -> date | None:
    for k in range(0, 13):
        base = add_months(today.replace(day=1), k)
        d = _safe_date(base.year, base.month, day)
        if d and d >= today:
            return d
    return None


class _Scanner:
    def __init__(self, text: str) -> None:
        self.text = text
        self.low = _fold(text)
        self.spans: list[tuple[int, int]] = []

    def take(self, pattern: str) -> re.Match | None:
        """Primeira ocorrência ainda não consumida; marca o trecho como usado."""
        for m in re.finditer(r"(?<![\w/])(?:" + pattern + r")(?![\w/])", self.low):
            s, e = m.span()
            if any(s < b and a < e for a, b in self.spans):
                continue
            self.spans.append((s, e))
            return m
        return None

    def untake(self) -> None:
        self.spans.pop()

    def rest(self) -> str:
        out, last = [], 0
        for s, e in sorted(self.spans):
            out.append(self.text[last:s])
            last = e
        out.append(self.text[last:])
        rest = " ".join(" ".join(out).split())
        rest = re.sub(r"(?:\s+(?:até|ate|para|pra|no|na|em|às|as|de|dia|e))+(?=\s*[.,;:!?]?\s*$)", "", rest,
                      flags=re.IGNORECASE)
        return rest.strip(" ,;:-–").strip()


def _hour(h: int, period: str | None) -> int:
    if period in ("tarde", "noite") and h < 12:
        return h + 12
    if period == "manha" and h == 12:
        return 0
    return h


_PERIOD = r"(?:\s*(?:da|de|a)\s+(manha|tarde|noite|madrugada))?"
_CLOCK = r"(\d{1,2})(?:\s*(?:h|:)\s*(\d{2})?|\s*horas?)?"


def _mk_time(h: str, m: str | None, period: str | None) -> time | None:
    hour, minute = _hour(int(h), period), int(m or 0)
    return time(hour, minute) if hour < 24 and minute < 60 else None


def _parse_time(sc: _Scanner) -> tuple[time | None, time | None]:
    # intervalo: "das 14h às 16h", "14:00-15:30"
    m = (sc.take(rf"(?:das|de)\s+{_CLOCK}{_PERIOD}\s+(?:as|ate(?:\s+as)?)\s+{_CLOCK}{_PERIOD}")
         or sc.take(r"(\d{1,2})[h:](\d{2})?()\s*[-–]\s*(\d{1,2})[h:](\d{2})?()"))
    if m:
        g = m.groups()
        start, end = _mk_time(g[0], g[1], g[2] or g[5]), _mk_time(g[3], g[4], g[5])
        if start and end:
            return start, end
        sc.untake()
    for word, value in (("meio[- ]dia(?: e meia)?", time(12, 0)), ("meia[- ]noite", time(0, 0))):
        m = sc.take(rf"(?:(?:ao|a|as)\s+)?{word}")
        if m:
            return (time(12, 30) if "meia" in m.group(0).split("dia")[-1] else value), None
    patterns = (
        # "daqui a 3 dias" e "de 1 a 3 de março" não são horários
        rf"(?<!daqui )(?:as|a|a partir das|la pelas)\s+(\d{{1,2}})"
        rf"(?!\d|\s*(?:dias?|semanas?|mes(?:es)?|anos?|minutos?)\b|\s+de\s+(?:{_MONTH_NAMES})\b)"
        rf"(?:\s*(?:h|:)\s*(\d{{2}})?|\s*horas?)?"
        rf"(?:\s+e\s+(meia))?{_PERIOD}",
        rf"(\d{{1,2}})\s*(?:h|:)\s*(\d{{2}})?(?:\s+e\s+(meia))?{_PERIOD}",
        r"(\d{1,2})()()\s*(?:da|de)\s+(manha|tarde|noite|madrugada)",
    )
    for pat in patterns:
        m = sc.take(pat)
        if m:
            h, mm, half, period = m.groups()
            t = _mk_time(h, "30" if half else mm, period)
            if t:
                return t, None
            sc.untake()
    return None, None


def _parse_recurrence(sc: _Scanner, today: date) -> tuple[str | None, date | None]:
    if sc.take(r"(?:todos os dias|todo santo dia|todo dia(?!\s+\d)|diariamente)"):
        return "FREQ=DAILY", today
    if sc.take(r"(?:(?:em )?todos os dias uteis|todo dia util|(?:nos )?dias uteis)"):
        d = today
        while d.weekday() > 4:
            d += timedelta(days=1)
        return "FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR", d
    m = sc.take(rf"(?:(?:toda|todas as|todo|todos os|as|aos)\s+)?"
                rf"({_WDS}(?:(?:\s*,\s*|\s+e\s+)(?:as\s+|aos\s+)?{_WDS})*)")
    # sem "toda/todo", só o plural indica repetição ("às terças", "segundas e quartas")
    plurals = len(re.findall(r"(?:segunda|terca|quarta|quinta|sexta|sabado|domingo)s", m.group(1))) if m else 0
    if m and (m.group(0).startswith("tod") or plurals > 1 or (plurals and m.group(0) != m.group(1))):
        days = sorted({WEEKDAYS[w] for w in re.findall(_WD, m.group(1))})
        first = min(next_weekday(today, d) for d in days)
        return "FREQ=WEEKLY;BYDAY=" + ",".join(BYDAY[d] for d in days), first
    if m:
        sc.untake()
    m = sc.take(r"(?:todo mes(?:,)?\s+(?:no )?dia|todo dia|todos os meses(?:,)?\s+(?:no )?dia)\s+(\d{1,2})")
    if m and 1 <= int(m.group(1)) <= 31:
        n = int(m.group(1))
        return f"FREQ=MONTHLY;BYMONTHDAY={n}", _day_of_month(today, n)
    if sc.take(r"(?:toda semana|todas as semanas|semanalmente)"):
        return "FREQ=WEEKLY", None
    if sc.take(r"(?:a cada (?:duas|2) semanas|quinzenalmente)"):
        return "FREQ=WEEKLY;INTERVAL=2", None
    if sc.take(r"(?:todo mes|todos os meses|mensalmente)"):
        return "FREQ=MONTHLY", None
    if sc.take(r"(?:todo ano|todos os anos|anualmente)"):
        return "FREQ=YEARLY", None
    return None, None


def _parse_day(sc: _Scanner, now: datetime) -> tuple[date | None, time | None]:
    today = now.date()
    for pat, delta in ((r"depois de amanha", 2), (r"anteontem", -2), (r"amanha", 1), (r"ontem", -1), (r"hoje", 0)):
        if sc.take(_PREP + pat):
            return today + timedelta(days=delta), None

    unit = r"(minutos?|horas?|dias?|semanas?|mes(?:es)?|anos?)"
    m = (sc.take(rf"(?:daqui(?:\s+a)?|dentro de|em)\s+{_NUM}\s+{unit}")
         or sc.take(rf"{_NUM}\s+{unit}\s+a partir de hoje"))
    if m:
        n, u = _num(m.group(1)), m.group(2)
        if u.startswith("minuto") or u.startswith("hora"):
            moment = now + (timedelta(minutes=n) if u.startswith("minuto") else timedelta(hours=n))
            return moment.date(), moment.time().replace(second=0, microsecond=0)
        if u.startswith("dia"):
            return today + timedelta(days=n), None
        if u.startswith("semana"):
            return today + timedelta(weeks=n), None
        return add_months(today, n if u.startswith("m") else 12 * n), None

    m = sc.take(_PREP + r"(\d{1,2})[/](\d{1,2})(?:[/](\d{2,4}))?") or sc.take(
        _PREP + rf"(\d{{1,2}})(?:º)?\s+de\s+{_MONTH}(?:\s+de\s+(\d{{4}}))?")
    if m:
        d_, mon, year = m.group(1), m.group(2), m.group(3)
        month = int(mon) if mon.isdigit() else MONTHS[mon]
        if year:
            y = int(year) + (2000 if len(year) == 2 else 0)
            found = _safe_date(y, month, int(d_))
        else:
            found = _upcoming(today, month, int(d_))
        if found:
            return found, None
        sc.untake()

    m = sc.take(r"(?:(?:ate|para|pra|no|em)\s+(?:o\s+)?)?dia\s+(\d{1,2})(?:\s+do\s+(?:mes que vem|proximo mes))?")
    if m and 1 <= int(m.group(1)) <= 31:
        n = int(m.group(1))
        if "mes" in m.group(0):
            base = add_months(today.replace(day=1), 1)
            return date(base.year, base.month, min(n, calendar.monthrange(base.year, base.month)[1])), None
        found = _day_of_month(today, n)
        if found:
            return found, None

    m = sc.take(_PREP + _WD + r"(?:[- ]feira)?\s+d[ae]\s+(?:semana que vem|proxima semana)")
    if m:
        return next_weekday(today, 0, strictly=True) + timedelta(days=WEEKDAYS[m.group(1)]), None

    if sc.take(_PREP + r"(?:fim|final) d[eo] mes"):
        return date(today.year, today.month, calendar.monthrange(today.year, today.month)[1]), None
    if sc.take(_PREP + r"(?:inicio|comeco) do (?:mes que vem|proximo mes)"):
        return add_months(today.replace(day=1), 1), None
    if sc.take(_PREP + r"(?:fim|final) de semana"):
        return (today if today.weekday() >= 5 else next_weekday(today, 5)), None
    if sc.take(_PREP + r"(?:fim|final) da semana"):
        return next_weekday(today, 4), None
    if sc.take(_PREP + r"(?:semana que vem|proxima semana)"):
        return next_weekday(today, 0, strictly=True), None
    if sc.take(_PREP + r"(?:mes que vem|proximo mes)"):
        return add_months(today, 1), None
    if sc.take(_PREP + r"(?:ano que vem|proximo ano)"):
        return add_months(today, 12), None

    # dia da semana. "segunda", "quarta"... também são ordinais ("segunda versão"): sozinhos, só valem com
    # contexto (preposição, "-feira", "próxima", "que vem", horário depois ou fim da frase).
    qualifier = r"(?:(proxima|proximo)\s+)?"
    suffix = r"(?:[- ]feira)?(\s+que vem)?"
    pattern = r"((?:(?:ate|para|pra|no|na|em|nesta|nessa|neste|nesse|esta|essa|este|esse)\s+(?:o\s+|a\s+)?)?)" \
        + qualifier + _WD + suffix
    for m in re.finditer(r"(?<![\w/])" + pattern + r"(?![\w/])", sc.low):
        prep, nxt, wd, after = m.groups()
        s, e = m.span()
        if any(s < b and a < e for a, b in sc.spans):
            continue
        tail = sc.low[e:].strip()
        weekend = wd in ("sabado", "domingo")
        plain_ok = (weekend or "feira" in m.group(0) or not tail or tail[0] in ".,;!?"
                    or re.match(r"(?:as|a partir|de manha|a tarde|a noite|\d)", tail)
                    or any(a <= e + 1 and b > e for a, b in sc.spans))
        if not (prep or nxt or after or plain_ok):
            continue
        sc.spans.append((s, e))
        # "segunda" dito na própria segunda pode virar a da semana que vem se o horário já passou
        sc.bare_weekday = not (nxt or after or re.match(r"(?:n?est|n?ess)[ae]\b", prep))
        return next_weekday(today, WEEKDAYS[wd], strictly=bool(nxt or after)), None
    return None, None


def parse(text: str, now: datetime | None = None) -> Parsed:
    now = now or local_now()
    sc = _Scanner(text or "")
    rrule, rec_day = _parse_recurrence(sc, now.date())
    start, end = _parse_time(sc)
    day, rel_time = _parse_day(sc, now)
    start = start or rel_time
    if start is None:
        m = sc.take(r"(?:de|pela|na|a)\s+(manha|tarde|noite)") if (day or rrule) else None
        if m:
            start = {"manha": time(9, 0), "tarde": time(14, 0), "noite": time(19, 0)}[m.group(1)]
    explicit = day is not None
    day = day or rec_day
    passed = start is not None and start <= now.time().replace(tzinfo=None)
    if explicit and not rrule and passed and day == now.date() and getattr(sc, "bare_weekday", False):
        day += timedelta(days=7)
    if rrule and not explicit and day == now.date() and start is not None and start <= now.time().replace(tzinfo=None):
        # "toda segunda às 9h" dito na segunda à tarde começa na semana que vem
        following = rrulestr(rrule, dtstart=datetime.combine(day, start)).after(now.replace(tzinfo=None))
        day = following.date() if following else day
    if day is None and (start is not None or rrule):
        day = now.date()
        if start is not None and start <= now.time().replace(tzinfo=None):
            day += timedelta(days=1)
    return Parsed(day=day, at=start, end=end, rrule=rrule, rest=sc.rest(), explicit_day=explicit)


def parse_day(text: str, now: datetime | None = None) -> Parsed:
    """Para um campo que só tem data ("sexta", "15/03 às 10h"): aceita também o formato AAAA-MM-DD[ HH:MM]."""
    m = re.fullmatch(r"\s*(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}):(\d{2})(?::\d{2})?)?\s*", text or "")
    if m:
        y, mo, d, h, mi = m.groups()
        day = _safe_date(int(y), int(mo), int(d))
        if day:
            return Parsed(day=day, at=time(int(h), int(mi)) if h else None, explicit_day=True)
        return Parsed(rest=text)
    return parse(text, now)
