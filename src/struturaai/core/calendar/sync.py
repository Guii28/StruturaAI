"""Sincronização nos dois sentidos entre os calendários locais ligados ao Google e o Google Agenda.

Ordem: primeiro recebe (com syncToken, incremental), depois envia o que mudou aqui. Quando o mesmo
compromisso mudou nos dois lados, nada é sobrescrito: vira um conflito para o usuário escolher.
Convidados e lembretes não são sincronizados (nenhum convite é enviado a ninguém).
"""

from __future__ import annotations

import logging
import re
import sqlite3
from datetime import UTC, date, datetime, timedelta
from typing import Any

import orjson

from struturaai.core.calendar import recurrence
from struturaai.core.calendar.google import GoogleClient, GoogleError
from struturaai.core.calendar.store import EventStore
from struturaai.core.db.connection import transaction
from struturaai.core.memory.store import NotFound
from struturaai.core.tasks.when import to_utc_iso, zone
from struturaai.shared.ids import new_id
from struturaai.shared.timeutil import local_tz_name, utc_now_iso

log = logging.getLogger(__name__)
ACTOR = "google"
COLORS = ("#F26A38", "#4C7DF0", "#3FAE7A", "#A66BD6", "#E0A63A", "#2FA6B8")
_CONTENT = ("title", "description", "location", "starts_at", "ends_at", "all_day", "rrule", "exdates")


def _j(v: Any) -> str:
    return orjson.dumps(v).decode()


# ---------------------------------------------------------------------- conversões
def _instant(node: dict[str, Any], fallback_tz: str) -> tuple[str, bool, str]:
    """{date} ou {dateTime, timeZone} -> (valor guardado, dia inteiro, fuso)."""
    tz = node.get("timeZone") or fallback_tz
    if node.get("date"):
        return node["date"], True, tz
    moment = datetime.fromisoformat(node["dateTime"].replace("Z", "+00:00"))
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=zone(tz))
    return to_utc_iso(moment), False, tz


def _exdates(lines: list[str], fallback_tz: str) -> list[str]:
    out: list[str] = []
    for line in lines:
        if not line.startswith("EXDATE"):
            continue
        head, _, values = line.partition(":")
        m = re.search(r"TZID=([^;:]+)", head)
        tz = m.group(1) if m else fallback_tz
        for raw in values.split(","):
            if len(raw) == 8:
                out.append(f"{raw[:4]}-{raw[4:6]}-{raw[6:]}")
                continue
            moment = datetime.strptime(raw.rstrip("Z"), "%Y%m%dT%H%M%S")
            out.append(to_utc_iso(moment.replace(tzinfo=UTC if raw.endswith("Z") else zone(tz))))
    return sorted(set(out))


def from_remote(item: dict[str, Any], fallback_tz: str) -> dict[str, Any]:
    starts_at, all_day, tz = _instant(item["start"], fallback_tz)
    ends_at = _instant(item.get("end") or item["start"], tz)[0]
    if all_day and ends_at <= starts_at:
        ends_at = (date.fromisoformat(starts_at) + timedelta(days=1)).isoformat()
    lines = item.get("recurrence") or []
    rule = next((line for line in lines if line.startswith("RRULE:")), None)
    try:
        rrule = recurrence.normalize_rrule(rule)
    except ValueError:
        log.warning("repetição do Google não suportada: guardando só a primeira data")
        rrule = None
    return {"title": (item.get("summary") or "(sem título)")[:200], "description": item.get("description") or "",
            "location": item.get("location") or "", "starts_at": starts_at, "ends_at": ends_at,
            "all_day": int(all_day), "tz": tz, "rrule": rrule, "exdates": _exdates(lines, tz) if rrule else []}


def to_remote(local: dict[str, Any]) -> dict[str, Any]:
    tz = local["tz"]
    body: dict[str, Any] = {"summary": local["title"], "description": local["description"],
                            "location": local["location"]}
    for key, value in (("start", local["starts_at"]), ("end", local["ends_at"])):
        if local["all_day"]:
            body[key] = {"date": value, "dateTime": None, "timeZone": None}
        else:
            body[key] = {"dateTime": value, "timeZone": tz, "date": None}
    lines: list[str] = []
    if local["rrule"]:
        lines.append("RRULE:" + local["rrule"])
        if local["exdates"]:
            if local["all_day"]:
                lines.append("EXDATE;VALUE=DATE:" + ",".join(x.replace("-", "") for x in local["exdates"]))
            else:
                stamps = [re.sub(r"[-:]", "", x) for x in local["exdates"]]
                lines.append("EXDATE:" + ",".join(stamps))
    body["recurrence"] = lines
    return body


class GoogleSync:
    def __init__(self, events: EventStore) -> None:
        self.events = events
        self.mem = events.mem
        self.conn: sqlite3.Connection = events.conn

    # ------------------------------------------------------------------ calendários
    async def refresh_calendars(self, client: GoogleClient) -> int:
        remote = await client.calendar_list()
        known = {r["external_id"]: r["id"] for r in self.conn.execute(
            "SELECT id, external_id FROM calendar WHERE source='google'")}
        with transaction(self.conn):
            for i, item in enumerate(remote):
                read_only = int(item.get("accessRole") not in ("owner", "writer"))
                name = (item.get("summaryOverride") or item.get("summary") or item["id"])[:120]
                if item["id"] in known:
                    self.conn.execute("UPDATE calendar SET name=?, read_only=? WHERE id=?",
                                      (name, read_only, known[item["id"]]))
                else:
                    self.conn.execute(
                        "INSERT INTO calendar(id, name, color, source, external_id, read_only, sync_enabled, "
                        "visible, created_at) VALUES (?,?,?,'google',?,?,?,1,?)",
                        (new_id(), name, item.get("backgroundColor") or COLORS[i % len(COLORS)], item["id"],
                         read_only, int(bool(item.get("primary"))), utc_now_iso()))
        return len(remote)

    # ------------------------------------------------------------------ ciclo
    async def sync(self, client: GoogleClient) -> dict[str, int]:
        totals = {"received": 0, "sent": 0, "conflicts": 0, "errors": 0}
        cals = self.conn.execute("SELECT * FROM calendar WHERE source='google' AND sync_enabled=1").fetchall()
        for cal in cals:
            try:
                totals["received"] += await self._pull(client, cal)
                if not cal["read_only"]:
                    totals["sent"] += await self._push(client, cal)
                self._state(cal["id"], error=None)
            except GoogleError as exc:
                self._state(cal["id"], error=str(exc))
                totals["errors"] += 1
                if exc.status in (0, 401):
                    raise
        totals["conflicts"] = self.conn.execute(
            "SELECT COUNT(*) FROM sync_conflict WHERE resolution IS NULL").fetchone()[0]
        return totals

    def _state(self, calendar_id: str, **values: Any) -> None:
        self.conn.execute("INSERT OR IGNORE INTO ext_sync_state(calendar_id) VALUES (?)", (calendar_id,))
        if "error" in values:
            self.conn.execute("UPDATE ext_sync_state SET last_error=? WHERE calendar_id=?",
                              (values["error"], calendar_id))
        if "token" in values:
            column = "last_full_sync_at" if values.get("full") else "last_incremental_at"
            self.conn.execute(f"UPDATE ext_sync_state SET sync_token=?, {column}=? WHERE calendar_id=?",
                              (values["token"], utc_now_iso(), calendar_id))

    async def _pull(self, client: GoogleClient, cal: sqlite3.Row) -> int:
        r = self.conn.execute("SELECT sync_token FROM ext_sync_state WHERE calendar_id=?", (cal["id"],)).fetchone()
        token = r["sync_token"] if r else None
        try:
            items, next_token = await client.events(cal["external_id"], token)
        except GoogleError as exc:
            if exc.status != 410:        # token expirado: sincronização completa de novo
                raise
            token = None
            items, next_token = await client.events(cal["external_id"], None)
        count = 0
        with transaction(self.conn):
            # séries antes das exceções, para a exceção encontrar a sua série
            for item in sorted(items, key=lambda x: bool(x.get("recurringEventId"))):
                count += self._apply(cal["id"], item)
            self._state(cal["id"], token=next_token, full=token is None)
        return count

    def _by_external(self, calendar_id: str, external_id: str) -> sqlite3.Row | None:
        return self.conn.execute(
            "SELECT e.*, n.title, n.summary, n.deleted_at FROM event e JOIN node n ON n.id=e.node_id "
            "WHERE e.calendar_id=? AND e.external_id=?", (calendar_id, external_id)).fetchone()

    @staticmethod
    def _content(row: sqlite3.Row) -> dict[str, Any]:
        return {"title": row["title"], "description": row["summary"] or "", "location": row["location"],
                "starts_at": row["starts_at"], "ends_at": row["ends_at"], "all_day": row["all_day"],
                "tz": row["tz"], "rrule": row["rrule"], "exdates": orjson.loads(row["exdates"])}

    def _apply(self, calendar_id: str, item: dict[str, Any]) -> int:
        local = self._by_external(calendar_id, item["id"])
        master = (self._by_external(calendar_id, item["recurringEventId"])
                  if item.get("recurringEventId") else None)
        original = None
        if item.get("recurringEventId") and item.get("originalStartTime"):
            original = _instant(item["originalStartTime"], local_tz_name())[0]
        if item.get("status") == "cancelled":
            if master is not None and original:
                self._exclude(master, original)
            if local is None or local["deleted_at"]:
                if local is not None:
                    self.conn.execute("UPDATE event SET remote_deleted=1, dirty=0 WHERE node_id=?",
                                      (local["node_id"],))
                return int(master is not None)
            if local["dirty"]:
                self._conflict(local, {"status": "cancelled", "etag": item.get("etag")})
                return 0
            # série cancelada leva junto as datas alteradas à parte que não têm mudança local pendente
            gone = [r[0] for r in self.conn.execute(
                "SELECT e.node_id FROM event e JOIN node n ON n.id=e.node_id AND n.deleted_at IS NULL "
                "WHERE e.recurrence_parent_id=? AND e.dirty=0", (local["node_id"],))]
            for node_id in (*gone, local["node_id"]):
                self.mem.delete_node(node_id, actor=ACTOR)
                self.conn.execute("UPDATE event SET remote_deleted=1 WHERE node_id=?", (node_id,))
            return 1
        if not item.get("start"):
            return 0
        remote = from_remote(item, local_tz_name())
        if local is None:
            node_id = self._insert(calendar_id, item, remote)
            if master is not None and original:
                self._exclude(master, original)
                self.conn.execute("UPDATE event SET recurrence_parent_id=?, original_start=? WHERE node_id=?",
                                  (master["node_id"], original, node_id))
            return 1
        if local["etag"] == item.get("etag"):
            return 0
        if local["deleted_at"]:
            # apagado aqui, mas alterado no Google depois: a alteração não pode se perder
            self.conn.execute("UPDATE node SET deleted_at=NULL WHERE id=?", (local["node_id"],))
            self._overwrite(local["node_id"], item, remote)
            return 1
        if local["dirty"]:
            mine = self._content(local)
            if all(mine[k] == remote[k] for k in _CONTENT):
                self.conn.execute("UPDATE event SET etag=?, dirty=0 WHERE node_id=?",
                                  (item.get("etag"), local["node_id"]))
                return 0
            self._conflict(local, item)
            return 0
        self._overwrite(local["node_id"], item, remote)
        return 1

    def _exclude(self, master: sqlite3.Row, original: str) -> None:
        r = self.conn.execute("SELECT exdates FROM event WHERE node_id=?", (master["node_id"],)).fetchone()
        exdates = sorted(set(orjson.loads(r["exdates"])) | {original})
        self.conn.execute("UPDATE event SET exdates=? WHERE node_id=?", (_j(exdates), master["node_id"]))
        self.events.reminders.refresh(master["node_id"])

    def _insert(self, calendar_id: str, item: dict, remote: dict) -> str:
        node = self.mem.create_entity("event", remote["title"], remote["description"] or None, actor=ACTOR)
        self.conn.execute(
            "INSERT INTO event(node_id, calendar_id, starts_at, ends_at, all_day, tz, rrule, exdates, location, "
            "external_id, etag, dirty) VALUES (?,?,?,?,?,?,?,?,?,?,?,0)",
            (node["id"], calendar_id, remote["starts_at"], remote["ends_at"], remote["all_day"], remote["tz"],
             remote["rrule"], _j(remote["exdates"]), remote["location"], item["id"], item.get("etag")))
        return node["id"]

    def _overwrite(self, node_id: str, item: dict, remote: dict) -> None:
        self.mem.update_node(node_id, {"title": remote["title"], "summary": remote["description"]}, actor=ACTOR)
        self.conn.execute(
            "UPDATE event SET starts_at=?, ends_at=?, all_day=?, tz=?, rrule=?, exdates=?, location=?, etag=?, "
            "dirty=0, remote_deleted=0 WHERE node_id=?",
            (remote["starts_at"], remote["ends_at"], remote["all_day"], remote["tz"], remote["rrule"],
             _j(remote["exdates"]), remote["location"], item.get("etag"), node_id))
        self.events.reminders.refresh(node_id)

    def _conflict(self, local: sqlite3.Row, remote_item: dict) -> None:
        self.conn.execute(
            "INSERT INTO sync_conflict(id, local_id, remote_snapshot, local_snapshot, detected_at) "
            "VALUES (?,?,?,?,?) ON CONFLICT(local_id) WHERE resolution IS NULL "
            "DO UPDATE SET remote_snapshot=excluded.remote_snapshot, local_snapshot=excluded.local_snapshot",
            (new_id(), local["node_id"], _j(remote_item), _j(self._content(local)), utc_now_iso()))

    async def _push(self, client: GoogleClient, cal: sqlite3.Row) -> int:
        count = 0
        deleted = self.conn.execute(
            "SELECT e.node_id, e.external_id FROM event e JOIN node n ON n.id=e.node_id "
            "WHERE e.calendar_id=? AND n.deleted_at IS NOT NULL AND e.external_id IS NOT NULL "
            "AND e.remote_deleted=0", (cal["id"],)).fetchall()
        for row in deleted:
            try:
                await client.delete_event(cal["external_id"], row["external_id"])
            except GoogleError as exc:
                if exc.status not in (404, 410):
                    raise
            self.conn.execute("UPDATE event SET remote_deleted=1, dirty=0 WHERE node_id=?", (row["node_id"],))
            count += 1
        pending = self.conn.execute(
            "SELECT e.*, n.title, n.summary, n.updated_at FROM event e JOIN node n ON n.id=e.node_id "
            "WHERE e.calendar_id=? AND n.deleted_at IS NULL AND e.dirty=1 AND NOT EXISTS "
            "(SELECT 1 FROM sync_conflict c WHERE c.local_id=e.node_id AND c.resolution IS NULL)",
            (cal["id"],)).fetchall()
        for row in pending:
            body = to_remote(self._content(row))
            try:
                if row["external_id"]:
                    try:
                        saved = await client.patch_event(cal["external_id"], row["external_id"], body, row["etag"])
                    except GoogleError as exc:
                        if exc.status == 412:
                            self._conflict(row, await client.get_event(cal["external_id"], row["external_id"]))
                            continue
                        if exc.status not in (404, 410):
                            raise
                        saved = await client.insert_event(cal["external_id"], _without_nulls(body))
                else:
                    saved = await client.insert_event(cal["external_id"], _without_nulls(body))
            except GoogleError as exc:
                if exc.status in (400, 403):      # um item recusado não trava os outros
                    self._state(cal["id"], error=f"“{row['title']}” não foi aceito pelo Google.")
                    continue
                raise
            current = self.conn.execute("SELECT updated_at FROM node WHERE id=?", (row["node_id"],)).fetchone()
            self.conn.execute("UPDATE event SET external_id=?, etag=?, dirty=? WHERE node_id=?",
                              (saved["id"], saved.get("etag"), int(current[0] != row["updated_at"]),
                               row["node_id"]))
            count += 1
        return count

    # ------------------------------------------------------------------ conflitos
    def conflicts(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT c.*, n.title FROM sync_conflict c JOIN node n ON n.id=c.local_id AND n.deleted_at IS NULL "
            "WHERE c.resolution IS NULL ORDER BY c.detected_at").fetchall()
        out = []
        for r in rows:
            remote = orjson.loads(r["remote_snapshot"])
            local = orjson.loads(r["local_snapshot"])
            gone = remote.get("status") == "cancelled"
            out.append({"id": r["id"], "event_id": r["local_id"], "title": r["title"], "local": _summary(local),
                        "remote": "Excluído no Google" if gone else _summary(from_remote(remote, local["tz"])),
                        "detected_at": r["detected_at"]})
        return out

    def resolve(self, conflict_id: str, choice: str) -> None:
        if choice not in ("local", "remote"):
            raise ValueError("escolha inválida")
        r = self.conn.execute("SELECT * FROM sync_conflict WHERE id=? AND resolution IS NULL",
                              (conflict_id,)).fetchone()
        if r is None:
            raise NotFound(conflict_id)
        remote = orjson.loads(r["remote_snapshot"])
        node_id = r["local_id"]
        gone = remote.get("status") == "cancelled"
        with transaction(self.conn):
            if choice == "local":
                if gone:
                    self.conn.execute("UPDATE event SET external_id=NULL, etag=NULL, dirty=1 WHERE node_id=?",
                                      (node_id,))
                else:
                    self.conn.execute("UPDATE event SET etag=?, dirty=1 WHERE node_id=?",
                                      (remote.get("etag"), node_id))
            elif gone:
                self.mem.delete_node(node_id, actor="user")
                self.conn.execute("UPDATE event SET remote_deleted=1, dirty=0 WHERE node_id=?", (node_id,))
            else:
                self._overwrite(node_id, remote, from_remote(remote, local_tz_name()))
            self.conn.execute("UPDATE sync_conflict SET resolution=?, resolved_at=? WHERE id=?",
                              (choice, utc_now_iso(), conflict_id))


def _without_nulls(body: dict[str, Any]) -> dict[str, Any]:
    """Os nulos servem para limpar campos no PATCH; na criação são retirados."""
    return {k: ({a: b for a, b in v.items() if b is not None} if isinstance(v, dict) else v)
            for k, v in body.items()}


def _summary(c: dict[str, Any]) -> str:
    if c["all_day"]:
        when = f"{date.fromisoformat(c['starts_at']):%d/%m/%Y} (dia inteiro)"
    else:
        moment = datetime.fromisoformat(c["starts_at"].replace("Z", "+00:00")).astimezone(zone())
        when = f"{moment:%d/%m/%Y %H:%M}"
    place = f" · {c['location']}" if c.get("location") else ""
    return f"{c['title']} · {when}{place}"
