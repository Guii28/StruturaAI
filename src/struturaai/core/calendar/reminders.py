"""Lembretes de tarefas e compromissos. Cada alvo tem no máximo um lembrete, com a antecedência em minutos.

Para compromissos que se repetem, o aviso disparado fica guardado (é ele que pode ser adiado) e uma linha
nova é agendada para a próxima ocorrência.
Os avisos só saem com o StruturaAI aberto; os perdidos há menos de um dia são mostrados na volta.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

import orjson

from struturaai.core.calendar import recurrence
from struturaai.core.db.connection import transaction
from struturaai.core.tasks.when import combine_utc, day_label, from_utc, to_utc_iso, zone
from struturaai.shared.ids import new_id
from struturaai.shared.timeutil import utc_now_iso

DATE_ONLY_AT = time(9, 0)           # lembretes de itens sem horário contam a partir das 9h
MISSED_LIMIT = timedelta(hours=24)


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


class ReminderStore:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def minutes(self, target_id: str) -> int | None:
        r = self.conn.execute("SELECT minutes_before FROM reminder WHERE target_id=? AND status<>'dismissed'",
                              (target_id,)).fetchone()
        return r[0] if r else None

    def set(self, target_id: str, minutes_before: int | None, now: datetime | None = None) -> None:
        with transaction(self.conn):
            self.conn.execute("DELETE FROM reminder WHERE target_id=?", (target_id,))
            if minutes_before is None or minutes_before < 0:
                return
            rid = new_id()
            self.conn.execute(
                "INSERT INTO reminder(id, target_id, minutes_before, status, created_at) VALUES (?,?,?,'pending',?)",
                (rid, target_id, int(minutes_before), utc_now_iso()))
            self._schedule(rid, now or datetime.now(UTC))

    def refresh(self, target_id: str, now: datetime | None = None) -> None:
        """Recalcula o disparo depois que o horário do alvo mudou."""
        minutes = self.minutes(target_id)
        if minutes is not None:
            self.set(target_id, minutes, now)

    # ------------------------------------------------------------------ cálculo
    def _next_start(self, target_id: str, after: datetime) -> tuple[str, datetime] | None:
        """(chave, instante-base) da próxima ocorrência que começa depois de `after`."""
        ev = self.conn.execute("SELECT * FROM event WHERE node_id=?", (target_id,)).fetchone()
        if ev is not None:
            for key, moment in recurrence.starts(ev["starts_at"], bool(ev["all_day"]), ev["tz"], ev["rrule"],
                                                 orjson.loads(ev["exdates"])):
                base = moment.replace(hour=DATE_ONLY_AT.hour) if ev["all_day"] else moment
                if base > after:
                    return key, base
            return None
        t = self.conn.execute("SELECT due_at, due_tz, due_is_date_only, status FROM task WHERE node_id=?",
                              (target_id,)).fetchone()
        if t is None or not t["due_at"] or t["status"] in ("done", "cancelled"):
            return None
        if t["due_is_date_only"]:
            base = from_utc(combine_utc(date.fromisoformat(t["due_at"]), DATE_ONLY_AT, t["due_tz"]), t["due_tz"])
        else:
            base = from_utc(t["due_at"], t["due_tz"])
        return (t["due_at"], base) if base > after else None

    def _schedule(self, reminder_id: str, after: datetime) -> None:
        r = self.conn.execute("SELECT * FROM reminder WHERE id=?", (reminder_id,)).fetchone()
        found = self._next_start(r["target_id"], after)
        if found is None:
            self.conn.execute("UPDATE reminder SET status='fired', fire_at=NULL, occurrence_start=NULL, "
                              "snoozed_until=NULL WHERE id=?", (reminder_id,))
            return
        key, base = found
        self.conn.execute(
            "UPDATE reminder SET status='pending', fire_at=?, occurrence_start=?, snoozed_until=NULL WHERE id=?",
            (to_utc_iso(base - timedelta(minutes=r["minutes_before"])), key, reminder_id))

    # ------------------------------------------------------------------ disparo
    def due(self, now: datetime | None = None) -> list[dict[str, Any]]:
        """Lembretes vencidos. Já marca como disparados (ou agenda a próxima ocorrência)."""
        now = now or datetime.now(UTC)
        rows = self.conn.execute(
            "SELECT r.*, n.title, n.type FROM reminder r JOIN node n ON n.id=r.target_id "
            "WHERE r.status='pending' AND n.deleted_at IS NULL AND COALESCE(r.snoozed_until, r.fire_at) <= ? "
            "ORDER BY r.fire_at", (to_utc_iso(now),)).fetchall()
        out = []
        for r in rows:
            planned = _parse(r["snoozed_until"] or r["fire_at"])
            base = _parse(r["fire_at"]) + timedelta(minutes=r["minutes_before"])
            with transaction(self.conn):
                recurring = self.conn.execute("SELECT 1 FROM event WHERE node_id=? AND rrule IS NOT NULL",
                                              (r["target_id"],)).fetchone()
                self.conn.execute("UPDATE reminder SET status='fired', snoozed_until=NULL WHERE id=?", (r["id"],))
                # um aviso adiado já teve a próxima ocorrência agendada no primeiro disparo
                if recurring and not r["snoozed_until"]:
                    self.conn.execute("DELETE FROM reminder WHERE target_id=? AND status='fired' AND id<>?",
                                      (r["target_id"], r["id"]))
                    following = new_id()
                    self.conn.execute(
                        "INSERT INTO reminder(id, target_id, minutes_before, status, created_at) "
                        "VALUES (?,?,?,'pending',?)", (following, r["target_id"], r["minutes_before"], utc_now_iso()))
                    self._schedule(following, max(base, now - MISSED_LIMIT))
            if now - planned > MISSED_LIMIT:
                continue
            local = base.astimezone(zone())
            when = f"{day_label(local.date(), now.astimezone(zone()).date())} às {local:%H:%M}"
            kind = "Tarefa" if r["type"] == "task" else "Compromisso"
            all_day = self.conn.execute(
                "SELECT 1 FROM task WHERE node_id=? AND due_is_date_only=1 UNION "
                "SELECT 1 FROM event WHERE node_id=? AND all_day=1", (r["target_id"], r["target_id"])).fetchone()
            if all_day:
                when = day_label(local.date(), now.astimezone(zone()).date())
            out.append({"id": r["id"], "target_id": r["target_id"], "kind": r["type"], "title": r["title"],
                        "body": f"{kind} · {when}"})
        return out

    def snooze(self, reminder_id: str, minutes: int, now: datetime | None = None) -> bool:
        now = now or datetime.now(UTC)
        with transaction(self.conn):
            cur = self.conn.execute(
                "UPDATE reminder SET status='pending', snoozed_until=?, fire_at=COALESCE(fire_at, ?) WHERE id=?",
                (to_utc_iso(now + timedelta(minutes=minutes)), to_utc_iso(now), reminder_id))
        return cur.rowcount > 0
