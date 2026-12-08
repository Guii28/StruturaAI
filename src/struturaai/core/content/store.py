"""Conteúdos: itens, fluxo de produção, histórico de etapas, arquivos e visões.

Cada conteúdo é um nó do grafo (`node.type = 'content'`) com uma linha em `content_item`. Cliente,
projeto e responsável ficam em colunas (para consulta) e em arestas (para o grafo). Datas são locais.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path, PureWindowsPath
from typing import Any

from struturaai.core.db.connection import transaction
from struturaai.core.memory.store import MemoryStore, NotFound
from struturaai.core.memory.text import name_similarity, normalize
from struturaai.core.org.store import OrgStore
from struturaai.shared.ids import new_id
from struturaai.shared.timeutil import utc_now_iso

WORKFLOW_ID = "wf_content"
# etapas de que as visões dependem: podem ser renomeadas e reordenadas, mas não removidas
SYSTEM_STAGES = ("awaiting_approval", "approved", "published")
PLATFORMS = ("Instagram", "TikTok", "YouTube", "Facebook", "LinkedIn", "WhatsApp", "Site", "E-mail", "Outro")
FORMATS = ("Reels", "Vídeo curto", "Vídeo longo", "Stories", "Carrossel", "Post", "Foto", "Áudio", "Artigo")
CONTENT_TYPES = ("Vídeo", "Foto", "Design", "Texto", "Áudio", "Campanha")
VIEWS = ("all", "awaiting_approval", "overdue", "published", "week", "no_script", "open")
_VIDEO_WORDS = ("video", "reel", "short", "tiktok", "youtube")
_TEXT_LIMITS = {"platform": 60, "format": 60, "content_type": 60, "script": 100_000, "caption": 10_000,
                "notes": 20_000}
_DATE_FIELDS = ("planned_at", "publish_at")
_LINK_FIELDS = ("client_id", "project_id", "owner_id")
FIELDS = ("title", "description", *_TEXT_LIMITS, *_DATE_FIELDS, *_LINK_FIELDS, "space_id")
FILE_KINDS = {
    "video": (".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v", ".mts"),
    "photo": (".jpg", ".jpeg", ".png", ".webp", ".heic", ".tif", ".tiff", ".raw", ".cr2", ".nef", ".gif"),
    "audio": (".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac"),
    "pdf": (".pdf",),
    "script": (".txt", ".md", ".doc", ".docx", ".odt", ".rtf"),
}
FILE_KIND_LABELS = {"video": "Vídeo", "photo": "Imagem", "audio": "Áudio", "pdf": "PDF", "script": "Roteiro/texto",
                    "reference": "Referência", "other": "Arquivo"}


def parse_when(value: Any) -> str | None:
    """Aceita AAAA-MM-DD ou DD/MM/AAAA, com HH:MM opcional. Devolve AAAA-MM-DD[THH:MM]."""
    text = " ".join(str(value or "").split())
    if not text:
        return None
    m = (re.fullmatch(r"(?P<y>\d{4})-(?P<m>\d\d)-(?P<d>\d\d)(?:[T ](?P<h>\d\d):(?P<n>\d\d)(?::\d\d)?)?", text)
         or re.fullmatch(r"(?P<d>\d\d?)/(?P<m>\d\d?)/(?P<y>\d{4})(?: (?:às )?(?P<h>\d\d?)[:h](?P<n>\d\d))?", text))
    if m:
        try:
            when = datetime(int(m["y"]), int(m["m"]), int(m["d"]), int(m["h"] or 0), int(m["n"] or 0))
        except ValueError:
            pass
        else:
            return when.strftime("%Y-%m-%dT%H:%M" if m["h"] is not None else "%Y-%m-%d")
    raise ValueError(f"data inválida: {text} (use DD/MM/AAAA, com hora opcional)")


def is_late(publish_at: str | None, done: bool, now: datetime) -> bool:
    if done or not publish_at:
        return False
    return publish_at < now.strftime("%Y-%m-%dT%H:%M" if "T" in publish_at else "%Y-%m-%d")


def week_bounds(today: date) -> tuple[str, str]:
    """Segunda a domingo da semana de `today`."""
    start = today - timedelta(days=today.weekday())
    return start.isoformat(), (start + timedelta(days=6)).isoformat()


def file_kind(path: str) -> str:
    ext = PureWindowsPath(path).suffix.lower()
    return next((k for k, exts in FILE_KINDS.items() if ext in exts), "other")


class ContentStore:
    def __init__(self, memory_store: MemoryStore, org: OrgStore | None = None) -> None:
        self.mem = memory_store
        self.org = org or OrgStore(memory_store)
        self.conn: sqlite3.Connection = memory_store.conn

    def _log(self, row_id: str, op: str, before: Any, after: Any, actor: str,
             operation_id: str | None = None) -> None:
        self.mem._log("content_item", row_id, op, before, after, actor, operation_id)

    # ================================================================== etapas
    def stages(self) -> list[dict[str, Any]]:
        return [{**s, "system": s["code"] in SYSTEM_STAGES} for s in self.org.stages(WORKFLOW_ID)]

    def stage(self, stage_id: str) -> dict[str, Any]:
        st = self.org.stage(stage_id)
        if st["workflow_id"] != WORKFLOW_ID or st["archived"]:
            raise ValueError("etapa inválida para conteúdos")
        return st

    def find_stage(self, text: str) -> dict[str, Any] | None:
        key = normalize(text)
        exact = next((s for s in self.stages() if normalize(s["label"]) == key or s["code"] == key), None)
        return exact or self.org.find_stage(text, WORKFLOW_ID)

    def create_stage(self, label: str, color: str | None = None, *, actor: str = "user") -> dict[str, Any]:
        """Nova etapa, antes da primeira etapa final (para não ficar depois de “Publicado”)."""
        with transaction(self.conn):
            st = self.org.create_stage(label, color, workflow_id=WORKFLOW_ID, actor=actor)
            others = [s for s in self.stages() if s["id"] != st["id"]]
            at = next((i for i, s in enumerate(others) if s["is_terminal"]), len(others))
            ids = [s["id"] for s in others]
            ids.insert(at, st["id"])
            self.org.reorder_stages(ids)
        return self.org.stage(st["id"])

    def update_stage(self, stage_id: str, values: dict[str, Any], *, actor: str = "user") -> dict[str, Any]:
        self.stage(stage_id)
        if set(values) - {"label", "color"}:
            raise ValueError("só o nome e a cor da etapa podem ser alterados")
        return self.org.update_stage(stage_id, values, actor=actor)

    def move_stage_order(self, stage_id: str, offset: int) -> None:
        ids = [s["id"] for s in self.stages()]
        if stage_id not in ids:
            raise NotFound(stage_id)
        i = ids.index(stage_id)
        ids.insert(max(0, min(len(ids) - 1, i + offset)), ids.pop(i))
        self.org.reorder_stages(ids)

    def archive_stage(self, stage_id: str, move_to: str, *, actor: str = "user") -> int:
        """Remove uma etapa; os conteúdos nela vão para `move_to`."""
        st, dest = self.stage(stage_id), self.stage(move_to)
        if st["code"] in SYSTEM_STAGES:
            raise ValueError(f"a etapa “{st['label']}” é usada pelas visões e não pode ser removida (só renomeada)")
        if dest["id"] == stage_id:
            raise ValueError("escolha outra etapa para receber os conteúdos")
        with transaction(self.conn):
            ids = [r[0] for r in self.conn.execute("SELECT node_id FROM content_item WHERE stage_id=?", (stage_id,))]
            for cid in ids:
                self._set_stage(cid, stage_id, dest, actor, note=f"etapa “{st['label']}” removida")
            self.conn.execute("UPDATE workflow_stage SET archived=1 WHERE id=?", (stage_id,))
            self.mem._log("workflow_stage", stage_id, "update", {"archived": False},
                          {"archived": True, "moved_to": move_to}, actor)
        return len(ids)

    # ================================================================== leitura
    _SQL = (
        "SELECT n.id, n.title, n.summary, n.space_id, n.created_at, n.updated_at, n.created_by, c.*, "
        "st.code AS stage_code, st.label AS stage_label, st.color AS stage_color, st.is_terminal, "
        "cl.title AS client_title, pr.title AS project_title, ow.title AS owner_title, sp.title AS space_title, "
        "(SELECT COUNT(*) FROM content_file f WHERE f.content_id=n.id AND f.deleted_at IS NULL) AS files_count "
        "FROM content_item c JOIN node n ON n.id=c.node_id AND n.deleted_at IS NULL "
        "JOIN workflow_stage st ON st.id=c.stage_id "
        "LEFT JOIN node cl ON cl.id=c.client_org_id AND cl.deleted_at IS NULL "
        "LEFT JOIN node pr ON pr.id=c.project_id AND pr.deleted_at IS NULL "
        "LEFT JOIN node ow ON ow.id=c.owner_person_id AND ow.deleted_at IS NULL "
        "LEFT JOIN node sp ON sp.id=n.space_id AND sp.deleted_at IS NULL ")

    @staticmethod
    def _row(r: sqlite3.Row, now: datetime) -> dict[str, Any]:
        out = {"id": r["id"], "title": r["title"], "description": r["summary"] or "", "space_id": r["space_id"],
               "space_title": r["space_title"] or "", "created_at": r["created_at"], "updated_at": r["updated_at"],
               "created_by": r["created_by"], "files_count": r["files_count"]}
        for k in _TEXT_LIMITS:
            out[k] = r[k]
        for k in (*_DATE_FIELDS, "published_at"):
            out[k] = r[k] or ""
        for key, col, title in (("client", "client_org_id", "client_title"), ("project", "project_id", "project_title"),
                                ("owner", "owner_person_id", "owner_title")):
            out[f"{key}_id"] = r[col] if r[title] is not None else None
            out[f"{key}_title"] = r[title] or ""
        out.update({"stage_id": r["stage_id"], "stage_code": r["stage_code"], "stage_label": r["stage_label"],
                    "stage_color": r["stage_color"] or "#8B9BB4", "is_published": r["stage_code"] == "published",
                    "is_done": bool(r["is_terminal"]),
                    "overdue": is_late(r["publish_at"], bool(r["is_terminal"]), now),
                    "has_script": bool(r["script"].strip())})
        return out

    def get(self, content_id: str, now: datetime | None = None) -> dict[str, Any]:
        r = self.conn.execute(self._SQL + "WHERE n.id=?", (content_id,)).fetchone()
        if r is None:
            raise NotFound(content_id)
        return self._row(r, now or datetime.now())

    def detail(self, content_id: str) -> dict[str, Any]:
        return {**self.get(content_id), "files": self.files(content_id), "history": self.stage_history(content_id)}

    def list(self, *, view: str = "all", client_id: str | None = None, project_id: str | None = None,
             space_id: str | None = None, stage_id: str | None = None, platform: str = "", query: str = "",
             videos_only: bool = False, date_from: str | None = None, date_to: str | None = None,
             scope: Any = None, limit: int = 1000, now: datetime | None = None) -> list[dict[str, Any]]:
        """`date_from`/`date_to` filtram pela data de publicação (inclusive). `scope` isola um espaço."""
        if view not in VIEWS:
            raise ValueError(f"visão desconhecida: {view}")
        now = now or datetime.now()
        conds: list[str] = []
        args: list[Any] = []
        for col, value in (("c.client_org_id", client_id), ("c.project_id", project_id), ("c.stage_id", stage_id)):
            if value:
                conds.append(f"{col}=?")
                args.append(value)
        if platform:
            conds.append("c.platform=? COLLATE NOCASE")
            args.append(platform)
        if view == "awaiting_approval":
            conds.append("st.code='awaiting_approval'")
        elif view == "published":
            conds.append("st.code='published'")
        elif view in ("overdue", "week", "no_script", "open"):
            conds.append("st.is_terminal=0")
        if view == "week":
            date_from, date_to = week_bounds(now.date())
        if date_from:
            conds.append("substr(c.publish_at, 1, 10)>=?")
            args.append(date_from)
        if date_to:
            conds.append("substr(c.publish_at, 1, 10)<=?")
            args.append(date_to)
        sql = self._SQL + (("WHERE " + " AND ".join(conds)) if conds else "")
        rows = [self._row(r, now) for r in self.conn.execute(sql, args)]
        if view == "overdue":
            rows = [c for c in rows if c["overdue"]]
        elif view == "no_script":
            rows = [c for c in rows if not c["has_script"]]
        if videos_only:
            rows = [c for c in rows if any(
                w in normalize(f"{c['content_type']} {c['format']} {c['platform']}") for w in _VIDEO_WORDS)]
        if space_id:
            ids = self.org.scope_ids(space_id)
            spaces = {i for i in ids if self.org._is_space(i)}
            rows = [c for c in rows if (c["space_id"] in spaces if c["space_id"] else c["id"] in ids)]
        if scope is not None:
            rows = [c for c in rows if scope.allows_node(c["id"], c["space_id"])]
        if query:
            q = normalize(query)
            keys = ("title", "description", "script", "caption", "notes", "client_title", "project_title")
            rows = [c for c in rows if q in normalize(" ".join(c[k] for k in keys))]
        if view == "published":
            rows.sort(key=lambda c: (c["published_at"], c["publish_at"]), reverse=True)
        else:
            rows.sort(key=lambda c: (c["is_done"], c["publish_at"] or "9999", normalize(c["title"])))
        return rows[:limit]

    def counts(self, **filters: Any) -> dict[str, int]:
        now = filters.get("now") or datetime.now()
        rows = self.list(**filters)
        first, last = week_bounds(now.date())
        return {"all": len(rows),
                "awaiting_approval": sum(c["stage_code"] == "awaiting_approval" for c in rows),
                "overdue": sum(c["overdue"] for c in rows),
                "published": sum(c["is_published"] for c in rows),
                "week": sum(not c["is_done"] and first <= c["publish_at"][:10] <= last for c in rows),
                "no_script": sum(not c["is_done"] and not c["has_script"] for c in rows)}

    def find(self, text: str) -> list[dict[str, Any]]:
        """Conteúdos pelo ID ou por um título igual/parecido (os melhores primeiro)."""
        rows = self.list()
        key = normalize(text)
        for match in (lambda c: c["id"] == text, lambda c: normalize(c["title"]) == key,
                      lambda c: bool(key) and key in normalize(c["title"]),
                      lambda c: name_similarity(key, normalize(c["title"])) >= 0.85):
            found = [c for c in rows if match(c)]
            if found:
                return found
        return []

    # ================================================================== escrita
    def _clean_values(self, values: dict[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for k, v in values.items():
            if k not in FIELDS:
                raise ValueError(f"campo desconhecido: {k}")
            if k == "title":
                v = " ".join(str(v or "").split())[:200]
                if not v:
                    raise ValueError("o título não pode ficar vazio")
            elif k == "description":
                v = str(v or "").strip()[:4000]
            elif k in _TEXT_LIMITS:
                v = str(v or "")[:_TEXT_LIMITS[k]]
                if k in ("platform", "format", "content_type"):
                    v = " ".join(v.split())
            elif k in _DATE_FIELDS:
                v = parse_when(v)
            else:
                v = v or None
                if v and k == "client_id" and self.mem.node(v)["type"] not in ("organization", "person"):
                    raise ValueError("o cliente precisa ser uma empresa ou pessoa")
                if v and k == "project_id" and self.mem.node(v)["type"] != "project":
                    raise ValueError("projeto inválido")
                if v and k == "owner_id" and self.mem.node(v)["type"] != "person":
                    raise ValueError("o responsável precisa ser uma pessoa")
                if v and k == "space_id":
                    self.org.space(v)
            out[k] = v
        return out

    def _default_space(self, client_id: str | None, project_id: str | None) -> str | None:
        if project_id and (space := self.mem.node(project_id)["space_id"]):
            return space
        if client_id:
            r = self.conn.execute(
                "SELECT sp.node_id FROM space sp JOIN node n ON n.id=sp.node_id AND n.deleted_at IS NULL "
                "WHERE sp.entity_id=? AND sp.archived=0 ORDER BY sp.sort_order LIMIT 1", (client_id,)).fetchone()
            return r[0] if r else None
        return None

    def create(self, title: str, *, stage_id: str | None = None, actor: str = "user",
               operation_id: str | None = None, **values: Any) -> dict[str, Any]:
        v = self._clean_values({"title": title, **values})
        client, project = v.get("client_id"), v.get("project_id")
        if project and not client:
            r = self.conn.execute("SELECT client_org_id FROM project WHERE node_id=?", (project,)).fetchone()
            client = r[0] if r else None
        stage = self.stage(stage_id) if stage_id else self.stages()[0]
        space = v.get("space_id") or self._default_space(client, project)
        with transaction(self.conn):
            node = self.mem.create_entity("content", v["title"], v.get("description") or None, actor=actor,
                                          space_id=space, operation_id=operation_id)
            cid = node["id"]
            cols = {"node_id": cid, "workflow_id": WORKFLOW_ID, "stage_id": stage["id"],
                    **{k: v.get(k, "") for k in _TEXT_LIMITS}, **{k: v.get(k) for k in _DATE_FIELDS}}
            self.conn.execute(f"INSERT INTO content_item({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                              tuple(cols.values()))
            self._link(cid, "client_id", None, client, actor)
            self._link(cid, "project_id", None, project, actor)
            self._link(cid, "owner_id", None, v.get("owner_id"), actor)
            self._set_stage(cid, None, stage, actor)
            self._log(cid, "insert", None, {"title": v["title"], "status": stage["label"]}, actor, operation_id)
        return self.get(cid)

    def _link(self, content_id: str, field: str, old: str | None, new: str | None, actor: str) -> None:
        """Grava cliente/projeto/responsável na coluna e mantém a aresta correspondente no grafo."""
        if old == new:
            return
        column = {"client_id": "client_org_id", "project_id": "project_id", "owner_id": "owner_person_id"}[field]

        def edge(other: str) -> tuple[str, str, str]:
            if field == "project_id":
                return content_id, other, "part_of"
            return other, content_id, "has_part" if field == "client_id" else "responsible_for"

        self.conn.execute(f"UPDATE content_item SET {column}=? WHERE node_id=?", (new, content_id))
        if old:
            for e in self.conn.execute("SELECT id FROM edge WHERE src_id=? AND dst_id=? AND rel_type=? "
                                       "AND deleted_at IS NULL", edge(old)).fetchall():
                self.mem.delete_edge(e[0], actor=actor)
        if new:
            self.mem.add_edge(*edge(new), actor=actor)

    def update(self, content_id: str, values: dict[str, Any], *, actor: str = "user",
               operation_id: str | None = None) -> dict[str, Any]:
        before = self.get(content_id)
        v = self._clean_values(values)
        changed = {k: val for k, val in v.items() if (val or "") != (before.get(k) or "")}
        if not changed:
            return before
        if "space_id" not in changed and ("client_id" in changed or "project_id" in changed):
            # trocou de cliente ou projeto: o espaço acompanha, se não tinha sido escolhido à mão
            if before["space_id"] in (None, self._default_space(before["client_id"], before["project_id"])):
                space = self._default_space(changed.get("client_id", before["client_id"]),
                                            changed.get("project_id", before["project_id"]))
                if space != before["space_id"]:
                    changed["space_id"] = space
        node_changes = {("summary" if k == "description" else k): val
                        for k, val in changed.items() if k in ("title", "description")}
        columns = {k: val for k, val in changed.items() if k in _TEXT_LIMITS or k in _DATE_FIELDS}
        with transaction(self.conn):
            if node_changes:
                self.mem.update_node(content_id, node_changes, actor=actor, operation_id=operation_id)
            if columns:
                self.conn.execute(f"UPDATE content_item SET {', '.join(f'{k}=?' for k in columns)} WHERE node_id=?",
                                  (*columns.values(), content_id))
            for k in _LINK_FIELDS:
                if k in changed:
                    self._link(content_id, k, before[k], changed[k], actor)
            if "space_id" in changed:
                self.conn.execute("UPDATE node SET space_id=? WHERE id=?", (changed["space_id"], content_id))
            self.conn.execute("UPDATE node SET updated_at=?, updated_by=? WHERE id=?",
                              (utc_now_iso(), actor, content_id))
            self._log(content_id, "update", {k: before.get(k) for k in changed}, changed, actor, operation_id)
        return self.get(content_id)

    def _set_stage(self, content_id: str, old: str | None, stage: dict[str, Any], actor: str, *,
                   note: str = "", now: datetime | None = None) -> None:
        published = (now or datetime.now()).strftime("%Y-%m-%dT%H:%M") if stage["code"] == "published" else None
        self.conn.execute("UPDATE content_item SET stage_id=?, published_at=? WHERE node_id=?",
                          (stage["id"], published, content_id))
        self.conn.execute(
            "INSERT INTO content_stage_history(id, content_id, from_stage, to_stage, note, at, by_actor) "
            "VALUES (?,?,?,?,?,?,?)",
            (new_id(), content_id, old, stage["id"], " ".join(note.split())[:1000], utc_now_iso(), actor))
        self.conn.execute("UPDATE node SET updated_at=?, updated_by=? WHERE id=?", (utc_now_iso(), actor, content_id))

    def move(self, content_id: str, stage_id: str, *, note: str = "", actor: str = "user",
             operation_id: str | None = None, now: datetime | None = None) -> dict[str, Any]:
        """Muda a etapa de produção. Marcar como “Publicado” só registra: nada é publicado em rede social."""
        before = self.get(content_id)
        stage = self.stage(stage_id)
        if stage["id"] == before["stage_id"]:
            return before
        with transaction(self.conn):
            self._set_stage(content_id, before["stage_id"], stage, actor, note=note, now=now)
            self._log(content_id, "update", {"status": before["stage_label"]}, {"status": stage["label"]},
                      actor, operation_id)
        return self.get(content_id)

    def restore_stage(self, content_id: str, stage_id: str, published_at: str, *, actor: str = "user") -> None:
        """Desfaz uma mudança de etapa, devolvendo também a data em que tinha sido publicado."""
        with transaction(self.conn):
            self.move(content_id, stage_id, note="desfeito", actor=actor)
            self.conn.execute("UPDATE content_item SET published_at=? WHERE node_id=?",
                              (published_at or None, content_id))

    def stage_history(self, content_id: str) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT h.*, a.label AS from_label, b.label AS to_label FROM content_stage_history h "
            "LEFT JOIN workflow_stage a ON a.id=h.from_stage JOIN workflow_stage b ON b.id=h.to_stage "
            "WHERE h.content_id=? ORDER BY h.at DESC, h.rowid DESC", (content_id,))
        return [{"id": r["id"], "from_label": r["from_label"] or "", "to_label": r["to_label"], "note": r["note"],
                 "at": r["at"], "actor": r["by_actor"]} for r in rows]

    def delete(self, content_id: str, *, actor: str = "user",
               operation_id: str | None = None) -> dict[str, Any]:
        self.get(content_id)
        return self.mem.delete_node(content_id, actor=actor, operation_id=operation_id)

    # ================================================================== arquivos (só o caminho)
    def files(self, content_id: str) -> list[dict[str, Any]]:
        rows = self.conn.execute("SELECT * FROM content_file WHERE content_id=? AND deleted_at IS NULL "
                                 "ORDER BY rowid", (content_id,))
        return [self._file_row(r) for r in rows]

    def project_files(self, project_id: str) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT f.*, n.title AS content_title FROM content_file f JOIN content_item c ON c.node_id=f.content_id "
            "JOIN node n ON n.id=c.node_id AND n.deleted_at IS NULL WHERE c.project_id=? AND f.deleted_at IS NULL "
            "ORDER BY n.title, f.rowid", (project_id,))
        return [{**self._file_row(r), "content_title": r["content_title"]} for r in rows]

    @staticmethod
    def _file_row(r: sqlite3.Row) -> dict[str, Any]:
        path = r["path"]
        exists = True
        if not path.startswith("\\\\"):   # rede: não verifica, para não travar o Core
            try:
                exists = Path(path).exists()
            except OSError:
                exists = False
        return {"id": r["id"], "content_id": r["content_id"], "path": path,
                "name": PureWindowsPath(path).name or path, "label": r["label"], "kind": r["kind"],
                "kind_label": FILE_KIND_LABELS.get(r["kind"], "Arquivo"), "exists": exists}

    def add_file(self, content_id: str, path: str, *, label: str = "", kind: str = "",
                 actor: str = "user") -> dict[str, Any]:
        self.get(content_id)
        path = str(path or "").strip().strip('"')
        if not PureWindowsPath(path).is_absolute() and not path.startswith("/"):
            raise ValueError("informe o caminho completo do arquivo")
        if kind and kind not in FILE_KIND_LABELS:
            raise ValueError(f"tipo de arquivo inválido: {kind}")
        for f in self.files(content_id):
            if f["path"].lower() == path.lower():
                return f
        fid = new_id()
        with transaction(self.conn):
            self.conn.execute("INSERT INTO content_file(id, content_id, path, label, kind, created_by, created_at) "
                              "VALUES (?,?,?,?,?,?,?)", (fid, content_id, path[:1000], " ".join(label.split())[:120],
                                                         kind or file_kind(path), actor, utc_now_iso()))
            self._log(content_id, "update", None, {"file_added": PureWindowsPath(path).name}, actor)
        return next(f for f in self.files(content_id) if f["id"] == fid)

    def remove_file(self, file_id: str, *, actor: str = "user") -> str:
        """Desvincula o arquivo (o arquivo em si não é tocado). Devolve o ID do conteúdo."""
        r = self.conn.execute("SELECT * FROM content_file WHERE id=? AND deleted_at IS NULL", (file_id,)).fetchone()
        if r is None:
            raise NotFound(file_id)
        with transaction(self.conn):
            self.conn.execute("UPDATE content_file SET deleted_at=? WHERE id=?", (utc_now_iso(), file_id))
            self._log(r["content_id"], "update", {"file_removed": PureWindowsPath(r["path"]).name}, None, actor)
        return r["content_id"]
