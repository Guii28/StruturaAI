"""Tarefas e subtarefas: nó no grafo + linha em `task`, visões por data, projeto, cliente e prioridade."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, time, timedelta
from typing import Any

from struturaai.core.calendar import recurrence
from struturaai.core.calendar.reminders import ReminderStore
from struturaai.core.db.connection import transaction
from struturaai.core.memory.search import Scope
from struturaai.core.memory.store import NotFound
from struturaai.core.tasks.links import Links
from struturaai.core.tasks.when import combine_utc, day_label, from_utc, rrule_label, to_utc_iso, zone
from struturaai.shared.timeutil import local_now, local_tz_name, utc_now_iso

PRIORITIES = ("low", "normal", "high", "urgent")
PRIORITY_LABELS = {"low": "Baixa", "normal": "Normal", "high": "Alta", "urgent": "Urgente"}
PRIORITY_RANK = {"urgent": 0, "high": 1, "normal": 2, "low": 3}
STATUSES = ("pending", "in_progress", "waiting", "done", "cancelled")
STATUS_LABELS = {"pending": "A fazer", "in_progress": "Em andamento", "waiting": "Aguardando",
                 "done": "Concluída", "cancelled": "Cancelada"}
OPEN_STATUSES = ("pending", "in_progress", "waiting")
VIEWS = ("today", "tomorrow", "week", "overdue", "no_date", "open", "done")
GROUPS = ("date", "project", "client", "priority")
FIELDS = ("title", "description", "priority", "status", "due_day", "due_time", "project_id", "parent_id",
          "people", "rrule", "reminder_minutes")
_ROW_COLS = ("parent_task_id", "project_id", "priority", "status", "due_at", "due_tz", "due_is_date_only",
             "completed_at", "recurrence_rule", "sort_order")


class TaskStore:
    def __init__(self, links: Links, reminders: ReminderStore) -> None:
        self.links = links
        self.mem = links.mem
        self.conn: sqlite3.Connection = links.conn
        self.reminders = reminders

    # ------------------------------------------------------------------ leitura
    _SELECT = ("SELECT t.*, n.title, n.summary, n.space_id, n.created_at, n.updated_at, n.created_by "
               "FROM task t JOIN node n ON n.id=t.node_id AND n.deleted_at IS NULL ")

    def _raw(self, task_id: str) -> sqlite3.Row:
        r = self.conn.execute(self._SELECT + "WHERE t.node_id=?", (task_id,)).fetchone()
        if r is None:
            raise NotFound(task_id)
        return r

    def _view(self, r: sqlite3.Row, now: datetime) -> dict[str, Any]:
        due_day, due_time = "", ""
        if r["due_at"]:
            if r["due_is_date_only"]:
                due_day = r["due_at"]
            else:
                local = from_utc(r["due_at"], str(now.tzinfo) if now.tzinfo else None)
                due_day, due_time = local.date().isoformat(), f"{local:%H:%M}"
        open_ = r["status"] in OPEN_STATUSES
        overdue = False
        label = ""
        if due_day:
            day = date.fromisoformat(due_day)
            overdue = open_ and (day < now.date() or (day == now.date() and bool(due_time)
                                                      and due_time < f"{now:%H:%M}"))
            label = day_label(day, now.date()) + (f" · {due_time}" if due_time else "")
        project_id = r["project_id"] if self.links.title(r["project_id"]) else None
        client_id = self.links.client_of(project_id)
        subs = self.conn.execute(
            "SELECT COUNT(*), COALESCE(SUM(t.status='done'), 0) FROM task t JOIN node n ON n.id=t.node_id "
            "AND n.deleted_at IS NULL WHERE t.parent_task_id=? AND t.status<>'cancelled'", (r["node_id"],)).fetchone()
        people = self.links.people(r["node_id"])
        if client_id is None:
            client_id = next((p["id"] for p in people if p["type"] == "organization"), None)
        return {
            "id": r["node_id"], "title": r["title"], "description": r["summary"] or "",
            "priority": r["priority"], "priority_label": PRIORITY_LABELS[r["priority"]],
            "status": r["status"], "status_label": STATUS_LABELS[r["status"]], "done": r["status"] == "done",
            "due_day": due_day, "due_time": due_time, "due_label": label, "overdue": overdue,
            "project_id": project_id, "project_title": self.links.title(project_id),
            "client_id": client_id, "client_title": self.links.title(client_id),
            "space_id": r["space_id"], "space_title": self.links.title(r["space_id"]),
            "parent_id": r["parent_task_id"], "parent_title": self.links.title(r["parent_task_id"]),
            "people": people, "subtasks": subs[0], "subtasks_done": subs[1],
            "rrule": r["recurrence_rule"] or "", "rrule_label": rrule_label(r["recurrence_rule"]),
            "reminder_minutes": self.reminders.minutes(r["node_id"]),
            "completed_at": r["completed_at"], "created_at": r["created_at"], "updated_at": r["updated_at"],
            "created_by": r["created_by"],
        }

    def get(self, task_id: str, now: datetime | None = None) -> dict[str, Any]:
        return self._view(self._raw(task_id), now or local_now())

    def subtasks(self, task_id: str, now: datetime | None = None) -> list[dict[str, Any]]:
        now = now or local_now()
        rows = self.conn.execute(self._SELECT + "WHERE t.parent_task_id=? ORDER BY t.sort_order, n.created_at",
                                 (task_id,))
        return [self._view(r, now) for r in rows.fetchall()]

    def list(self, view: str = "open", *, project_id: str | None = None, client_id: str | None = None,
             priority: str | None = None, person_id: str | None = None, query: str = "",
             scope: Scope | None = None, now: datetime | None = None, limit: int = 500) -> list[dict[str, Any]]:
        if view not in VIEWS:
            raise ValueError("visão desconhecida")
        now = now or local_now()
        today = now.date()
        done = view == "done"
        cond = "t.status='done'" if done else "t.status IN ('pending','in_progress','waiting')"
        rows = self.conn.execute(self._SELECT + f"WHERE {cond}").fetchall()
        words = query.casefold().split()
        out = []
        for r in rows:
            if scope is not None and not Links.in_scope(scope, r["node_id"], r["space_id"], r["project_id"]):
                continue
            if project_id and r["project_id"] != project_id:
                continue
            if priority and r["priority"] != priority:
                continue
            if words and not all(w in f"{r['title']} {r['summary'] or ''}".casefold() for w in words):
                continue
            t = self._view(r, now)
            if client_id and t["client_id"] != client_id and all(p["id"] != client_id for p in t["people"]):
                continue
            if person_id and all(p["id"] != person_id for p in t["people"]):
                continue
            day = date.fromisoformat(t["due_day"]) if t["due_day"] else None
            keep = {
                "today": day == today,
                "tomorrow": day == today + timedelta(days=1),
                "week": day is not None and today <= day <= today + timedelta(days=6),
                "overdue": t["overdue"],
                "no_date": day is None,
                "open": True,
                "done": True,
            }[view]
            if keep:
                out.append(t)
        if done:
            out.sort(key=lambda t: t["completed_at"] or "", reverse=True)
        else:
            out.sort(key=lambda t: (t["due_day"] or "9999", t["due_time"] or "99:99",
                                    PRIORITY_RANK[t["priority"]], t["title"].casefold()))
        return out[:limit]

    def counts(self, now: datetime | None = None, scope: Scope | None = None) -> dict[str, int]:
        items = self.list("open", now=now, scope=scope, limit=100000)
        today = (now or local_now()).date()
        days = [(date.fromisoformat(t["due_day"]) if t["due_day"] else None, t) for t in items]
        return {
            "today": sum(d == today for d, _ in days),
            "tomorrow": sum(d == today + timedelta(days=1) for d, _ in days),
            "week": sum(d is not None and today <= d <= today + timedelta(days=6) for d, _ in days),
            "overdue": sum(t["overdue"] for _, t in days),
            "no_date": sum(d is None for d, _ in days),
            "open": len(items),
        }

    @staticmethod
    def group(items: list[dict[str, Any]], by: str, now: datetime | None = None) -> list[dict[str, Any]]:
        """[{key, title, items}] mantendo a ordem dos itens dentro de cada grupo."""
        if by not in GROUPS:
            raise ValueError("agrupamento desconhecido")
        today = (now or local_now()).date()
        groups: dict[str, dict[str, Any]] = {}
        for t in items:
            if by == "project":
                key, title, rank = t["project_id"] or "", t["project_title"] or "Sem projeto", \
                    (not t["project_id"], t["project_title"].casefold())
            elif by == "client":
                key, title, rank = t["client_id"] or "", t["client_title"] or "Sem cliente", \
                    (not t["client_id"], t["client_title"].casefold())
            elif by == "priority":
                key, title, rank = t["priority"], t["priority_label"], (PRIORITY_RANK[t["priority"]],)
            elif t["overdue"]:
                key, title, rank = "overdue", "Atrasadas", (0, "")
            elif t["due_day"]:
                day = date.fromisoformat(t["due_day"])
                key, title, rank = t["due_day"], day_label(day, today), (1, t["due_day"])
            else:
                key, title, rank = "", "Sem prazo", (2, "")
            groups.setdefault(key, {"key": key, "title": title, "rank": rank, "items": []})["items"].append(t)
        return [{k: g[k] for k in ("key", "title", "items")}
                for g in sorted(groups.values(), key=lambda g: g["rank"])]

    def find(self, ref: str, *, include_done: bool = False, scope: Scope | None = None) -> dict[str, Any]:
        """Tarefa por id ou pelo título (ou parte dele). Nunca adivinha entre várias."""
        try:
            return self.get(ref)
        except NotFound:
            pass
        items = self.list("open", query=ref, scope=scope)
        if include_done:
            items += self.list("done", query=ref, scope=scope)
        exact = [t for t in items if t["title"].casefold() == ref.strip().casefold()]
        items = exact or items
        if not items:
            raise NotFound(ref)
        if len(items) > 1:
            raise ValueError("há mais de uma tarefa parecida: " + "; ".join(
                f"{t['title']} (id {t['id']})" for t in items[:5]))
        return items[0]

    # ------------------------------------------------------------------ escrita
    def _check_parent(self, task_id: str | None, parent_id: str | None) -> None:
        if not parent_id:
            return
        seen = {task_id}
        current: str | None = parent_id
        while current:
            if current in seen:
                raise ValueError("uma tarefa não pode ser subtarefa dela mesma")
            seen.add(current)
            current = self._raw(current)["parent_task_id"]

    @staticmethod
    def _due(day: date | None, at: time | None, tz: str) -> tuple[str | None, int]:
        if day is None:
            return None, 1
        if at is None:
            return day.isoformat(), 1
        return combine_utc(day, at, tz), 0

    def create(self, title: str, *, description: str = "", priority: str = "normal", status: str = "pending",
               due_day: date | None = None, due_time: time | None = None, project_id: str | None = None,
               parent_id: str | None = None, people: list[str] | None = None, space_id: str | None = None,
               rrule: str | None = None, reminder_minutes: int | None = None, actor: str = "user",
               tz: str | None = None) -> dict[str, Any]:
        if priority not in PRIORITIES or status not in STATUSES:
            raise ValueError("prioridade ou status inválido")
        rrule = recurrence.normalize_rrule(rrule)
        if rrule and due_day is None:
            due_day = local_now().date()
        tz = tz or local_tz_name()
        with transaction(self.conn):
            if parent_id:
                parent = self._raw(parent_id)
                project_id = project_id or parent["project_id"]
                space_id = space_id or parent["space_id"]
            project_id = self.links.check_project(project_id)
            space_id = space_id or self.links.space_for_project(project_id)
            node = self.mem.create_entity("task", title, description.strip() or None, actor=actor, space_id=space_id)
            due_at, date_only = self._due(due_day, due_time, tz)
            self.conn.execute(
                "INSERT INTO task(node_id, parent_task_id, project_id, priority, status, due_at, due_tz, "
                "due_is_date_only, completed_at, recurrence_rule) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (node["id"], parent_id, project_id, priority, status, due_at, tz, date_only,
                 utc_now_iso() if status == "done" else None, rrule))
            if parent_id:
                self.mem.add_edge(node["id"], parent_id, "part_of", actor=actor)
            self.links.set_project_edge(node["id"], project_id, actor=actor)
            if people:
                self.links.set_people(node["id"], people, actor=actor)
            self.reminders.set(node["id"], reminder_minutes)
            self.mem._log("task", node["id"], "insert", None, {"title": node["title"], "due_at": due_at}, actor)
        return self.get(node["id"])

    def update(self, task_id: str, changes: dict[str, Any], *, actor: str = "user") -> dict[str, Any]:
        """`changes` usa os nomes de FIELDS; due_day/due_time são date/time (ou None para limpar)."""
        unknown = set(changes) - set(FIELDS)
        if unknown:
            raise ValueError(f"campo desconhecido: {sorted(unknown)[0]}")
        before = self._raw(task_id)
        row = dict(before)
        with transaction(self.conn):
            node_changes = {}
            if "title" in changes and changes["title"] != before["title"]:
                node_changes["title"] = changes["title"]
            if "description" in changes and (changes["description"] or "") != (before["summary"] or ""):
                node_changes["summary"] = changes["description"] or ""
            if node_changes:
                self.mem.update_node(task_id, node_changes, actor=actor)
            if "priority" in changes:
                if changes["priority"] not in PRIORITIES:
                    raise ValueError("prioridade inválida")
                row["priority"] = changes["priority"]
            if "due_day" in changes or "due_time" in changes:
                current = self._view(before, local_now())
                day = changes.get("due_day", date.fromisoformat(current["due_day"]) if current["due_day"] else None)
                at = changes.get("due_time", time.fromisoformat(current["due_time"]) if current["due_time"] else None)
                row["due_tz"] = local_tz_name()
                row["due_at"], row["due_is_date_only"] = self._due(day, at, row["due_tz"])
            if "rrule" in changes:
                row["recurrence_rule"] = recurrence.normalize_rrule(changes["rrule"])
            if "project_id" in changes:
                row["project_id"] = self.links.check_project(changes["project_id"])
                self.links.set_project_edge(task_id, row["project_id"], actor=actor)
                space = self.links.space_for_project(row["project_id"])
                if space:
                    self.conn.execute("UPDATE node SET space_id=? WHERE id=?", (space, task_id))
            if "parent_id" in changes and changes["parent_id"] != before["parent_task_id"]:
                self._check_parent(task_id, changes["parent_id"])
                self.conn.execute(
                    "UPDATE edge SET deleted_at=? WHERE src_id=? AND dst_id=? AND rel_type='part_of' "
                    "AND deleted_at IS NULL", (utc_now_iso(), task_id, before["parent_task_id"] or ""))
                row["parent_task_id"] = changes["parent_id"] or None
                if row["parent_task_id"]:
                    self.mem.add_edge(task_id, row["parent_task_id"], "part_of", actor=actor)
            spawn = False
            if "status" in changes and changes["status"] != before["status"]:
                if changes["status"] not in STATUSES:
                    raise ValueError("status inválido")
                row["status"] = changes["status"]
                row["completed_at"] = utc_now_iso() if row["status"] == "done" else None
                spawn = row["status"] == "done" and bool(row["recurrence_rule"]) and bool(row["due_at"])
            next_rule = row["recurrence_rule"]
            if spawn:
                row["recurrence_rule"] = None       # a repetição passa para a próxima tarefa
            self._write_row(task_id, row)
            if "people" in changes:
                self.links.set_people(task_id, changes["people"] or [], actor=actor)
            minutes = changes.get("reminder_minutes", self.reminders.minutes(task_id))
            if spawn:
                self._spawn_next(task_id, row, next_rule, minutes, actor)
            self.reminders.set(task_id, minutes)
            self.mem._log("task", task_id, "update", {k: before[k] for k in _ROW_COLS},
                          {k: row[k] for k in _ROW_COLS}, actor)
        return self.get(task_id)

    def _write_row(self, task_id: str, row: dict[str, Any]) -> None:
        self.conn.execute(f"UPDATE task SET {', '.join(c + '=?' for c in _ROW_COLS)} WHERE node_id=?",
                          (*[row[c] for c in _ROW_COLS], task_id))
        self.conn.execute("UPDATE node SET updated_at=? WHERE id=?", (utc_now_iso(), task_id))

    def _spawn_next(self, task_id: str, row: dict[str, Any], rrule: str, minutes: int | None, actor: str) -> None:
        """Tarefa repetitiva concluída: cria a próxima, na primeira data da regra depois da atual."""
        tz = row["due_tz"] or local_tz_name()
        date_only = bool(row["due_is_date_only"])
        current = (datetime.combine(date.fromisoformat(row["due_at"]), time(), zone(tz)) if date_only
                   else from_utc(row["due_at"], tz))
        floor = max(current, datetime.combine(local_now().date(), time(), zone(tz)) - timedelta(seconds=1))
        key = row["due_at"] if date_only else to_utc_iso(current)
        following = next((m for _, m in recurrence.starts(key, date_only, tz, rrule) if m > floor), None)
        if following is None:
            return
        r = self._raw(task_id)
        self.create(r["title"], description=r["summary"] or "", priority=row["priority"],
                    due_day=following.date(), due_time=None if date_only else following.time(),
                    project_id=row["project_id"], parent_id=row["parent_task_id"],
                    people=[p["id"] for p in self.links.people(task_id)], space_id=r["space_id"],
                    rrule=rrule, reminder_minutes=minutes, actor=actor, tz=tz)

    # ------------------------------------------------------------------ desfazer e excluir
    def snapshot(self, task_id: str) -> dict[str, Any]:
        r = self._raw(task_id)
        return {"id": task_id, "title": r["title"], "summary": r["summary"], "space_id": r["space_id"],
                "row": {c: r[c] for c in _ROW_COLS}, "people": [p["id"] for p in self.links.people(task_id)],
                "reminder": self.reminders.minutes(task_id)}

    def restore_snapshot(self, snap: dict[str, Any]) -> None:
        task_id = snap["id"]
        with transaction(self.conn):
            self._raw(task_id)
            self.conn.execute("UPDATE node SET title=?, summary=?, space_id=? WHERE id=?",
                              (snap["title"], snap["summary"], snap["space_id"], task_id))
            self.mem.reindex(task_id)
            self._write_row(task_id, snap["row"])
            self.links.set_project_edge(task_id, snap["row"]["project_id"], actor="user")
            self.links.set_people(task_id, snap["people"], actor="user")
            self.reminders.set(task_id, snap["reminder"])

    def delete(self, task_id: str, *, actor: str = "user") -> dict[str, Any]:
        """Exclusão lógica da tarefa e das subtarefas. Devolve dados para desfazer."""
        self._raw(task_id)
        ids, todo = [], [task_id]
        while todo:
            current = todo.pop()
            ids.append(current)
            todo += [r[0] for r in self.conn.execute(
                "SELECT t.node_id FROM task t JOIN node n ON n.id=t.node_id AND n.deleted_at IS NULL "
                "WHERE t.parent_task_id=?", (current,))]
        payload: dict[str, list] = {"node_ids": [], "edge_ids": []}
        with transaction(self.conn):
            for i in ids:
                part = self.mem.delete_node(i, actor=actor)
                payload["node_ids"] += part["node_ids"]
                payload["edge_ids"] += part["edge_ids"]
        return payload

    def restore(self, payload: dict[str, Any]) -> None:
        self.mem.restore(payload)
