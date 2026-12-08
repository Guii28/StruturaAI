"""Visão geral (o dia em uma tela) e busca global em tudo o que o app guarda.

Junta dados que já existem nas outras partes do Core; não guarda nada próprio.
"""

from __future__ import annotations

import sqlite3
import time
from datetime import date, datetime, timedelta
from typing import Any

from struturaai.core.memory.store import TYPE_LABELS
from struturaai.core.memory.text import fts_query, tokens
from struturaai.shared.timeutil import local_now

# tipos de nó que aparecem na busca global e para onde cada um leva na interface
SEARCH_TYPES: dict[str, tuple[str, str]] = {
    "person": ("Pessoa", "contact"),
    "organization": ("Empresa", "contact"),
    "project": ("Projeto", "project"),
    "space": ("Espaço", "space"),
    "task": ("Tarefa", "task"),
    "event": ("Compromisso", "event"),
    "content": ("Conteúdo", "content"),
    "document": ("Documento", "document"),
    "conversation": ("Conversa", "conversation"),
    "memory": ("Memória", "memory"),
    "place": ("Lugar", "memory"),
    "topic": ("Assunto", "memory"),
}


class OverviewService:
    def __init__(self, conn: sqlite3.Connection, productivity: Any = None, org: Any = None,
                 content: Any = None) -> None:
        self.conn = conn
        self.productivity = productivity
        self.org = org
        self.content = content

    # ------------------------------------------------------------------ visão geral
    def get(self, today: date | None = None) -> dict[str, Any]:
        today = today or local_now().date()
        out: dict[str, Any] = {"today": today.isoformat(), "tasks_today": [], "tasks_overdue": [], "events": [],
                               "projects": [], "content_approval": [], "content_week": [], "suggestions": {},
                               "learned": []}
        if self.productivity is not None:
            tasks = self.productivity.tasks
            out["tasks_overdue"] = tasks.list("overdue", limit=30)
            out["tasks_today"] = tasks.list("today", limit=30)
            out["events"] = self.productivity.events.occurrences(today, today + timedelta(days=6))[:30]
        if self.org is not None:
            limit = (today + timedelta(days=14)).isoformat()
            out["projects"] = [p for p in self.org.store.projects(include_done=False, sort="due", limit=200)
                               if p.get("due_date") and p["due_date"] <= limit][:12]
        if self.content is not None:
            out["content_approval"] = self.content.list(view="awaiting_approval", limit=12)
            out["content_week"] = self.content.list(view="week", limit=12)
        out["suggestions"] = {
            "merge": self._count("SELECT COUNT(*) FROM merge_suggestion WHERE status='open'"),
            "space": self._count("SELECT COUNT(*) FROM space_suggestion WHERE status='open'"),
        }
        out["learned"] = [dict(r) for r in self.conn.execute(
            "SELECT n.id, m.text, m.kind, n.created_at FROM memory_item m JOIN node n ON n.id=m.node_id "
            "WHERE n.deleted_at IS NULL AND n.created_by='ai' AND m.status='active' "
            "ORDER BY n.created_at DESC LIMIT 6")] if self._has("memory_item", "status") else []
        out["counts"] = {"tasks_today": len(out["tasks_today"]), "tasks_overdue": len(out["tasks_overdue"]),
                         "events_today": sum(1 for e in out["events"] if e.get("start_day") == today.isoformat()),
                         "content_approval": len(out["content_approval"])}
        return out

    def _count(self, sql: str) -> int:
        try:
            return int(self.conn.execute(sql).fetchone()[0])
        except sqlite3.OperationalError:   # tabela de uma fase ainda não instalada
            return 0

    def _has(self, table: str, column: str) -> bool:
        return any(r[1] == column for r in self.conn.execute(f"PRAGMA table_info({table})"))

    # ------------------------------------------------------------------ busca global
    def search(self, query: str, *, limit: int = 40, types: list[str] | None = None) -> dict[str, Any]:
        """Busca textual em tudo: cadastros, projetos, tarefas, conteúdos, memória, trechos de documentos
        e mensagens das conversas. Só índices locais, rápida o bastante para cada letra digitada."""
        started = time.perf_counter()
        q = fts_query(query, op="AND")
        # prefixo curto ("cl") casa com quase tudo: ordenar por relevância custaria caro, então só
        # procura nos títulos e devolve na ordem do índice (a próxima letra já refina)
        short = all(len(t) < 4 for t in tokens(query))
        order = "" if short else "ORDER BY score "
        if not q:
            return {"query": query, "items": [], "ms": 0}
        wanted = [t for t in (types or SEARCH_TYPES) if t in SEARCH_TYPES]
        hits: dict[str, dict[str, Any]] = {}

        def add(row: sqlite3.Row, snippet: str, score: float) -> None:
            cur = hits.get(row["id"])
            if cur is not None:
                cur["score"] = min(cur["score"], score) - 0.5   # achado em mais de um lugar sobe
                return
            label, target = SEARCH_TYPES[row["type"]]
            hits[row["id"]] = {"id": row["id"], "type": row["type"], "type_label": TYPE_LABELS.get(row["type"], label),
                               "target": target, "title": row["title"] or "(sem título)",
                               "snippet": (snippet or "")[:200], "space_title": row["space_title"] or "",
                               "score": score}

        node_cols = "n.id, n.type, n.title, sp.title AS space_title"
        join_space = "LEFT JOIN node sp ON sp.id=n.space_id AND sp.deleted_at IS NULL "
        if wanted:
            marks = ",".join("?" * len(wanted))
            for r in self.conn.execute(
                    f"SELECT {node_cols}, n.summary, snippet(fts_node, 3, '[', ']', '…', 12) AS snip, "
                    "bm25(fts_node, 0.0, 8.0, 6.0, 1.0) AS score FROM fts_node "
                    "JOIN node n ON n.id=fts_node.node_id AND n.deleted_at IS NULL " + join_space +
                    f"WHERE fts_node MATCH ? AND n.type IN ({marks}) {order}LIMIT ?",
                    ("title : (" + q + ")" if short else q, *wanted, limit * 2)):
                add(r, r["snip"] if "[" in (r["snip"] or "") else (r["summary"] or ""), r["score"])
        if "document" in wanted and not short and self._table("fts_chunk"):
            for r in self.conn.execute(
                    f"SELECT {node_cols}, snippet(fts_chunk, 0, '[', ']', '…', 12) AS snip, "
                    "bm25(fts_chunk) AS score FROM fts_chunk JOIN doc_chunk c ON c.rid=fts_chunk.rowid "
                    "JOIN node n ON n.id=c.document_id AND n.deleted_at IS NULL " + join_space +
                    "WHERE fts_chunk MATCH ? ORDER BY score LIMIT ?", (q, limit * 2)):
                add(r, r["snip"], r["score"] + 1.0)
        if "conversation" in wanted and not short:
            for r in self.conn.execute(
                    f"SELECT {node_cols}, snippet(fts_message, 0, '[', ']', '…', 12) AS snip, "
                    "bm25(fts_message) AS score FROM fts_message JOIN message m ON m.rowid=fts_message.rowid "
                    "JOIN node n ON n.id=m.conversation_id AND n.deleted_at IS NULL " + join_space +
                    "WHERE fts_message MATCH ? ORDER BY score LIMIT ?", (q, limit * 2)):
                add(r, r["snip"], r["score"] + 2.0)
        items = sorted(hits.values(), key=lambda h: h["score"])[:limit]
        for it in items:
            it.pop("score")
        self._attach_subjects(items)
        return {"query": query, "items": items, "ms": round((time.perf_counter() - started) * 1000, 1)}

    def _table(self, name: str) -> bool:
        return self.conn.execute("SELECT 1 FROM sqlite_master WHERE name=?", (name,)).fetchone() is not None

    def _attach_subjects(self, items: list[dict[str, Any]]) -> None:
        """Fatos da memória mostram de quem falam; compromissos dizem o dia (para abrir o calendário nele)."""
        for it in items:
            if it["type"] == "event":
                r = self.conn.execute("SELECT starts_at FROM event WHERE node_id=?", (it["id"],)).fetchone()
                it["day"] = _local_day(r["starts_at"]) if r else ""
            if it["type"] != "memory":
                continue
            r = self.conn.execute("SELECT m.subject_id, s.title, s.type FROM memory_item m LEFT JOIN node s "
                                  "ON s.id=m.subject_id AND s.deleted_at IS NULL WHERE m.node_id=?",
                                  (it["id"],)).fetchone()
            if r and r["title"]:
                it["subject_id"], it["subject_title"], it["subject_type"] = r["subject_id"], r["title"], r["type"]


def _local_day(value: str) -> str:
    """Dia local de um instante UTC ("...Z") ou de uma data pura."""
    if len(value) <= 10:
        return value
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone().date().isoformat()
    except ValueError:
        return value[:10]
