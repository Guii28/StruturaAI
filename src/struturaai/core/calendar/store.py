"""Compromissos e calendários: nó no grafo + linha em `event`, repetições e ocorrências por período."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, time, timedelta
from typing import Any

import orjson

from struturaai.core.calendar import recurrence
from struturaai.core.calendar.reminders import ReminderStore
from struturaai.core.db.connection import transaction
from struturaai.core.memory.search import Scope
from struturaai.core.memory.store import NotFound
from struturaai.core.tasks.links import Links
from struturaai.core.tasks.when import combine_utc, day_bounds_utc, from_utc, rrule_label
from struturaai.shared.timeutil import local_now, local_tz_name, utc_now_iso

DEFAULT_CALENDAR = "cal_local"
FIELDS = ("title", "description", "start_day", "start_time", "end_day", "end_time", "location", "category",
          "calendar_id", "project_id", "people", "rrule", "reminder_minutes")
EVENT_COLS = ("calendar_id", "project_id", "starts_at", "ends_at", "all_day", "tz", "rrule", "exdates",
              "location", "category", "recurrence_parent_id", "original_start", "external_id", "etag",
              "dirty", "remote_deleted")


def _j(v: Any) -> str:
    return orjson.dumps(v).decode()


class EventStore:
    def __init__(self, links: Links, reminders: ReminderStore) -> None:
        self.links = links
        self.mem = links.mem
        self.conn: sqlite3.Connection = links.conn
        self.reminders = reminders

    # ------------------------------------------------------------------ calendários
    def calendars(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT c.*, s.last_error, s.last_incremental_at, s.last_full_sync_at FROM calendar c "
            "LEFT JOIN ext_sync_state s ON s.calendar_id=c.id ORDER BY c.source<>'local', c.is_default DESC, c.name")
        return [{"id": r["id"], "name": r["name"], "color": r["color"], "source": r["source"],
                 "read_only": bool(r["read_only"]), "sync_enabled": bool(r["sync_enabled"]),
                 "visible": bool(r["visible"]), "is_default": bool(r["is_default"]),
                 "last_error": r["last_error"] or "",
                 "last_sync_at": r["last_incremental_at"] or r["last_full_sync_at"] or ""} for r in rows]

    def calendar(self, calendar_id: str) -> dict[str, Any]:
        for c in self.calendars():
            if c["id"] == calendar_id:
                return c
        raise NotFound(calendar_id)

    def update_calendar(self, calendar_id: str, *, visible: bool | None = None,
                        sync_enabled: bool | None = None) -> dict[str, Any]:
        self.calendar(calendar_id)
        with transaction(self.conn):
            if visible is not None:
                self.conn.execute("UPDATE calendar SET visible=? WHERE id=?", (int(visible), calendar_id))
            if sync_enabled is not None:
                self.conn.execute("UPDATE calendar SET sync_enabled=? WHERE id=? AND source='google'",
                                  (int(sync_enabled), calendar_id))
        return self.calendar(calendar_id)

    # ------------------------------------------------------------------ leitura
    _SELECT = ("SELECT e.*, n.title, n.summary, n.space_id, n.created_at, n.updated_at, n.created_by, "
               "c.name AS calendar_name, c.color, c.source, c.read_only, c.visible "
               "FROM event e JOIN node n ON n.id=e.node_id AND n.deleted_at IS NULL "
               "JOIN calendar c ON c.id=e.calendar_id ")

    def _raw(self, event_id: str) -> sqlite3.Row:
        r = self.conn.execute(self._SELECT + "WHERE e.node_id=?", (event_id,)).fetchone()
        if r is None:
            raise NotFound(event_id)
        return r

    @staticmethod
    def _local_fields(starts_at: str, ends_at: str, all_day: bool) -> dict[str, str]:
        if all_day:
            last = date.fromisoformat(ends_at) - timedelta(days=1)
            return {"start_day": starts_at, "start_time": "", "end_day": last.isoformat(), "end_time": ""}
        tz = local_tz_name()
        a, b = from_utc(starts_at, tz), from_utc(ends_at, tz)
        return {"start_day": a.date().isoformat(), "start_time": f"{a:%H:%M}",
                "end_day": b.date().isoformat(), "end_time": f"{b:%H:%M}"}

    def _view(self, r: sqlite3.Row) -> dict[str, Any]:
        project_id = r["project_id"] if self.links.title(r["project_id"]) else None
        conflict = self.conn.execute("SELECT id FROM sync_conflict WHERE local_id=? AND resolution IS NULL",
                                     (r["node_id"],)).fetchone()
        return {
            "id": r["node_id"], "title": r["title"], "description": r["summary"] or "",
            "calendar_id": r["calendar_id"], "calendar_name": r["calendar_name"], "color": r["color"],
            "source": r["source"], "read_only": bool(r["read_only"]), "all_day": bool(r["all_day"]),
            **self._local_fields(r["starts_at"], r["ends_at"], bool(r["all_day"])),
            "location": r["location"], "category": r["category"],
            "rrule": r["rrule"] or "", "rrule_label": rrule_label(r["rrule"]),
            "project_id": project_id, "project_title": self.links.title(project_id),
            "space_id": r["space_id"], "space_title": self.links.title(r["space_id"]),
            "people": self.links.people(r["node_id"]),
            "reminder_minutes": self.reminders.minutes(r["node_id"]),
            "synced": bool(r["external_id"]), "conflict_id": conflict[0] if conflict else None,
            "updated_at": r["updated_at"], "created_by": r["created_by"],
        }

    def get(self, event_id: str) -> dict[str, Any]:
        return self._view(self._raw(event_id))

    def occurrences(self, first: date, last: date, *, scope: Scope | None = None, calendar_id: str | None = None,
                    include_hidden: bool = False) -> list[dict[str, Any]]:
        """Ocorrências entre as datas locais `first` e `last` (inclusive), em ordem de início."""
        tz = local_tz_name()
        window_start, window_end = day_bounds_utc(first, last, tz)
        rows = self.conn.execute(
            self._SELECT + "WHERE (e.rrule IS NOT NULL OR (substr(e.ends_at,1,10) >= ? "
            "AND substr(e.starts_at,1,10) <= ?))",
            ((first - timedelta(days=2)).isoformat(), (last + timedelta(days=2)).isoformat())).fetchall()
        out = []
        for r in rows:
            if calendar_id and r["calendar_id"] != calendar_id:
                continue
            if not include_hidden and not r["visible"]:
                continue
            if scope is not None and not Links.in_scope(scope, r["node_id"], r["space_id"], r["project_id"]):
                continue
            base = None
            for key, start, end in recurrence.expand(r["starts_at"], r["ends_at"], bool(r["all_day"]), r["tz"],
                                                     r["rrule"], orjson.loads(r["exdates"]),
                                                     window_start, window_end):
                base = base or self._view(r)
                if not r["all_day"]:
                    start, end = start.astimezone(window_start.tzinfo), end.astimezone(window_start.tzinfo)
                last_day = (end - timedelta(seconds=1)).date() if end > start else start.date()
                out.append({**base, "occurrence": key, "recurring": bool(r["rrule"]),
                            "start": start.isoformat(timespec="minutes"), "end": end.isoformat(timespec="minutes"),
                            "start_day": start.date().isoformat(), "end_day": last_day.isoformat(),
                            "start_time": "" if r["all_day"] else f"{start:%H:%M}",
                            "end_time": "" if r["all_day"] else f"{end:%H:%M}"})
        out.sort(key=lambda o: (o["start_day"], not o["all_day"], o["start_time"], o["title"].casefold()))
        return out

    def find(self, ref: str, *, scope: Scope | None = None, now: datetime | None = None) -> dict[str, Any]:
        """Compromisso por id ou título entre ontem e daqui a um ano. Nunca adivinha entre vários."""
        try:
            return self.get(ref)
        except NotFound:
            pass
        today = (now or local_now()).date()
        words = ref.casefold().split()
        found: dict[str, dict] = {}
        for o in self.occurrences(today - timedelta(days=1), today + timedelta(days=366), scope=scope,
                                  include_hidden=True):
            if all(w in o["title"].casefold() for w in words):
                found.setdefault(o["id"], o)
        items = list(found.values())
        exact = [o for o in items if o["title"].casefold() == ref.strip().casefold()]
        items = exact or items
        if not items:
            raise NotFound(ref)
        if len(items) > 1:
            raise ValueError("há mais de um compromisso parecido: " + "; ".join(
                f"{o['title']} em {o['start_day']} (id {o['id']})" for o in items[:5]))
        return self.get(items[0]["id"])

    # ------------------------------------------------------------------ escrita
    @staticmethod
    def _stored(start_day: date, start_time: time | None, end_day: date | None, end_time: time | None,
                tz: str) -> tuple[str, str, int]:
        if start_time is None:
            last = end_day or start_day
            if last < start_day:
                raise ValueError("o fim não pode ser antes do início")
            return start_day.isoformat(), (last + timedelta(days=1)).isoformat(), 1
        start = datetime.combine(start_day, start_time)
        if end_time is None:
            end = start + timedelta(hours=1)
            if end_day and end_day > start_day:
                end = datetime.combine(end_day, end.time())
        else:
            end = datetime.combine(end_day or start_day, end_time)
            if end <= start and end_day is None:
                end += timedelta(days=1)       # "das 23h à 1h"
        if end < start:
            raise ValueError("o fim não pode ser antes do início")
        return combine_utc(start.date(), start.time(), tz), combine_utc(end.date(), end.time(), tz), 0

    def _writable(self, calendar_id: str) -> None:
        if self.calendar(calendar_id)["read_only"]:
            raise ValueError("este calendário é somente leitura")

    def create(self, title: str, start_day: date, start_time: time | None = None, end_day: date | None = None,
               end_time: time | None = None, *, description: str = "", location: str = "", category: str = "",
               calendar_id: str = DEFAULT_CALENDAR, project_id: str | None = None,
               people: list[str] | None = None, rrule: str | None = None, reminder_minutes: int | None = None,
               space_id: str | None = None, actor: str = "user", tz: str | None = None) -> dict[str, Any]:
        tz = tz or local_tz_name()
        starts_at, ends_at, all_day = self._stored(start_day, start_time, end_day, end_time, tz)
        rrule = recurrence.normalize_rrule(rrule)
        with transaction(self.conn):
            self._writable(calendar_id)
            project_id = self.links.check_project(project_id)
            space_id = space_id or self.links.space_for_project(project_id)
            node = self.mem.create_entity("event", title, description.strip() or None, actor=actor,
                                          space_id=space_id)
            self.conn.execute(
                "INSERT INTO event(node_id, calendar_id, project_id, starts_at, ends_at, all_day, tz, rrule, "
                "location, category) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (node["id"], calendar_id, project_id, starts_at, ends_at, all_day, tz, rrule,
                 location.strip(), category.strip()))
            self.links.set_project_edge(node["id"], project_id, actor=actor)
            if people:
                self.links.set_people(node["id"], people, actor=actor)
            self.reminders.set(node["id"], reminder_minutes)
            self.mem._log("event", node["id"], "insert", None, {"title": node["title"], "starts_at": starts_at},
                          actor)
        return self.get(node["id"])

    def update(self, event_id: str, changes: dict[str, Any], *, actor: str = "user",
               occurrence: str | None = None) -> dict[str, Any]:
        """Altera o compromisso. Com `occurrence`, altera só aquela data de um compromisso repetitivo
        (a data sai da série e vira um compromisso próprio)."""
        unknown = set(changes) - set(FIELDS)
        if unknown:
            raise ValueError(f"campo desconhecido: {sorted(unknown)[0]}")
        before = self._raw(event_id)
        self._writable(before["calendar_id"])
        if occurrence and before["rrule"]:
            return self._detach(before, occurrence, changes, actor)
        row = dict(before)
        with transaction(self.conn):
            node_changes = {}
            if "title" in changes and changes["title"] != before["title"]:
                node_changes["title"] = changes["title"]
            if "description" in changes and (changes["description"] or "") != (before["summary"] or ""):
                node_changes["summary"] = changes["description"] or ""
            if node_changes:
                self.mem.update_node(event_id, node_changes, actor=actor)
            if {"start_day", "start_time", "end_day", "end_time"} & set(changes):
                row.update(self._retime(before, changes))
                if row["starts_at"] != before["starts_at"]:
                    # as datas já excluídas ou alteradas à parte continuam fora da série no novo horário
                    row["exdates"] = _j(sorted(self._moved_key(k, before, row) for k in
                                               orjson.loads(before["exdates"])))
                    for child in self._children(event_id):
                        self.conn.execute("UPDATE event SET original_start=? WHERE node_id=?",
                                          (self._moved_key(child["original_start"], before, row), child["node_id"]))
            for key in ("location", "category"):
                if key in changes:
                    row[key] = (changes[key] or "").strip()
            if "rrule" in changes:
                row["rrule"] = recurrence.normalize_rrule(changes["rrule"])
            if "calendar_id" in changes and changes["calendar_id"] != before["calendar_id"]:
                self._writable(changes["calendar_id"])
                if before["external_id"]:
                    raise ValueError("um compromisso já sincronizado não muda de calendário: exclua e crie de novo")
                row["calendar_id"] = changes["calendar_id"]
            if "project_id" in changes:
                row["project_id"] = self.links.check_project(changes["project_id"])
                self.links.set_project_edge(event_id, row["project_id"], actor=actor)
                space = self.links.space_for_project(row["project_id"])
                if space:
                    self.conn.execute("UPDATE node SET space_id=? WHERE id=?", (space, event_id))
            if "people" in changes:
                self.links.set_people(event_id, changes["people"] or [], actor=actor)
            row["dirty"] = 1
            self._write_row(event_id, row)
            self.reminders.set(event_id, changes.get("reminder_minutes", self.reminders.minutes(event_id)))
            self.mem._log("event", event_id, "update", {c: before[c] for c in EVENT_COLS},
                          {c: row[c] for c in EVENT_COLS}, actor)
        return self.get(event_id)

    def _retime(self, before: sqlite3.Row, changes: dict[str, Any]) -> dict[str, Any]:
        """Novo início/fim. Quem muda só o início mantém a duração."""
        cur = self._local_fields(before["starts_at"], before["ends_at"], bool(before["all_day"]))
        old_day = date.fromisoformat(cur["start_day"])
        old_time = time.fromisoformat(cur["start_time"]) if cur["start_time"] else None
        old_end_day = date.fromisoformat(cur["end_day"])
        old_end_time = time.fromisoformat(cur["end_time"]) if cur["end_time"] else None
        day = changes.get("start_day") or old_day
        at = changes.get("start_time", old_time)
        end_day, end_time = changes.get("end_day"), changes.get("end_time")
        if end_day is None and end_time is None:
            if at is None:
                end_day = day + (old_end_day - old_day)
            elif old_time is not None:
                duration = datetime.combine(old_end_day, old_end_time) - datetime.combine(old_day, old_time)
                end = datetime.combine(day, at) + duration
                end_day, end_time = end.date(), end.time()
        elif end_day is None and at is None:
            end_day = day + (old_end_day - old_day)
        tz = local_tz_name()
        starts_at, ends_at, all_day = self._stored(day, at, end_day, end_time, tz)
        return {"starts_at": starts_at, "ends_at": ends_at, "all_day": all_day, "tz": tz}

    @staticmethod
    def _moved_key(key: str, before: sqlite3.Row, after: dict[str, Any]) -> str:
        """A mesma ocorrência (chave de EXDATE) depois que o início da série mudou."""
        def local(value: str, all_day: Any, tz: str) -> datetime:
            if all_day:
                return datetime.combine(date.fromisoformat(value), time())
            return from_utc(value, tz).replace(tzinfo=None)

        old_first = local(before["starts_at"], before["all_day"], before["tz"])
        new_first = local(after["starts_at"], after["all_day"], after["tz"])
        day = local(key, before["all_day"], before["tz"]).date() + (new_first.date() - old_first.date())
        return day.isoformat() if after["all_day"] else combine_utc(day, new_first.time(), after["tz"])

    def _children(self, series_id: str) -> list[sqlite3.Row]:
        """Datas de uma série que foram alteradas e viraram compromissos próprios."""
        return self.conn.execute(self._SELECT + "WHERE e.recurrence_parent_id=?", (series_id,)).fetchall()

    def _detach(self, master: sqlite3.Row, occurrence: str, changes: dict[str, Any], actor: str) -> dict[str, Any]:
        view = self._view(master)
        all_day = bool(master["all_day"])
        if all_day:
            day = date.fromisoformat(occurrence)
            at = end_time = None
            end_day = day + (date.fromisoformat(view["end_day"]) - date.fromisoformat(view["start_day"]))
        else:
            start = from_utc(occurrence, local_tz_name())
            duration = (datetime.fromisoformat(master["ends_at"].replace("Z", "+00:00"))
                        - datetime.fromisoformat(master["starts_at"].replace("Z", "+00:00")))
            end = start + duration
            day, at, end_day, end_time = start.date(), start.time(), end.date(), end.time()
        moved = {"start_day", "start_time", "end_day", "end_time"} & set(changes)
        if moved:
            new_day = changes.get("start_day") or day
            new_at = changes.get("start_time", at)
            new_end_day, new_end_time = changes.get("end_day"), changes.get("end_time")
            if new_end_day is None and new_end_time is None:
                if new_at is None:
                    new_end_day = new_day + (end_day - day)
                elif at is not None:
                    shifted = datetime.combine(new_day, new_at) + (
                        datetime.combine(end_day, end_time) - datetime.combine(day, at))
                    new_end_day, new_end_time = shifted.date(), shifted.time()
            day, at, end_day, end_time = new_day, new_at, new_end_day, new_end_time
        with transaction(self.conn):
            self._add_exdate(master["node_id"], occurrence)
            new = self.create(
                changes.get("title", master["title"]), day, at, end_day, end_time,
                description=changes.get("description", master["summary"] or ""),
                location=changes.get("location", master["location"]),
                category=changes.get("category", master["category"]),
                calendar_id=master["calendar_id"], project_id=changes.get("project_id", master["project_id"]),
                people=changes.get("people", [p["id"] for p in self.links.people(master["node_id"])]),
                reminder_minutes=changes.get("reminder_minutes", self.reminders.minutes(master["node_id"])),
                space_id=master["space_id"], actor=actor)
            self.conn.execute("UPDATE event SET recurrence_parent_id=?, original_start=? WHERE node_id=?",
                              (master["node_id"], occurrence, new["id"]))
        return self.get(new["id"])

    def _add_exdate(self, event_id: str, occurrence: str) -> None:
        r = self._raw(event_id)
        exdates = sorted(set(orjson.loads(r["exdates"])) | {occurrence})
        self._set_exdates(event_id, exdates)

    def _set_exdates(self, event_id: str, exdates: list[str]) -> None:
        self.conn.execute("UPDATE event SET exdates=?, dirty=1 WHERE node_id=?", (_j(exdates), event_id))
        # o envio ao Google usa updated_at para saber se algo mudou enquanto a requisição estava no ar
        self.conn.execute("UPDATE node SET updated_at=? WHERE id=?", (utc_now_iso(), event_id))
        self.reminders.refresh(event_id)

    def _write_row(self, event_id: str, row: dict[str, Any]) -> None:
        self.conn.execute(f"UPDATE event SET {', '.join(c + '=?' for c in EVENT_COLS)} WHERE node_id=?",
                          (*[row[c] for c in EVENT_COLS], event_id))
        self.conn.execute("UPDATE node SET updated_at=? WHERE id=?", (utc_now_iso(), event_id))

    # ------------------------------------------------------------------ excluir e desfazer
    def snapshot(self, event_id: str) -> dict[str, Any]:
        r = self._raw(event_id)
        return {"id": event_id, "title": r["title"], "summary": r["summary"], "space_id": r["space_id"],
                "row": {c: r[c] for c in EVENT_COLS}, "people": [p["id"] for p in self.links.people(event_id)],
                "reminder": self.reminders.minutes(event_id)}

    def restore_snapshot(self, snap: dict[str, Any]) -> None:
        event_id = snap["id"]
        with transaction(self.conn):
            current = self._raw(event_id)
            row = dict(snap["row"])
            # o vínculo com o serviço externo continua o atual; a volta é enviada como alteração
            row.update(external_id=current["external_id"], etag=current["etag"], dirty=1)
            self.conn.execute("UPDATE node SET title=?, summary=?, space_id=? WHERE id=?",
                              (snap["title"], snap["summary"], snap["space_id"], event_id))
            self.mem.reindex(event_id)
            self._write_row(event_id, row)
            self.links.set_project_edge(event_id, row["project_id"], actor="user")
            self.links.set_people(event_id, snap["people"], actor="user")
            self.reminders.set(event_id, snap["reminder"])

    def delete(self, event_id: str, *, actor: str = "user", occurrence: str | None = None) -> dict[str, Any]:
        r = self._raw(event_id)
        self._writable(r["calendar_id"])
        if occurrence and r["rrule"]:
            with transaction(self.conn):
                self._add_exdate(event_id, occurrence)
                self.mem._log("event", event_id, "update", None, {"exdate": occurrence}, actor)
            return {"event_id": event_id, "exdate": occurrence}
        with transaction(self.conn):
            children = [self.mem.delete_node(c["node_id"], actor=actor) for c in self._children(event_id)]
            payload = self.mem.delete_node(event_id, actor=actor)
        return {**payload, "children": children}

    def restore(self, payload: dict[str, Any]) -> None:
        with transaction(self.conn):
            if payload.get("exdate"):
                r = self._raw(payload["event_id"])
                exdates = [x for x in orjson.loads(r["exdates"]) if x != payload["exdate"]]
                self._set_exdates(payload["event_id"], exdates)
                return
            nodes: list[str] = []
            for part in (payload, *payload.get("children", [])):
                self.mem.restore(part)
                nodes += part.get("node_ids", [])
            for nid in nodes:
                # já apagado no serviço externo: volta como compromisso novo
                self.conn.execute("UPDATE event SET external_id=NULL, etag=NULL, remote_deleted=0, dirty=1 "
                                  "WHERE node_id=? AND remote_deleted=1", (nid,))
                self.reminders.refresh(nid)
