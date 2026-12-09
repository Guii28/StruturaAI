"""Controladores expostos ao QML. Toda regra de negócio fica no Core; aqui só há estado de tela."""

from __future__ import annotations

import logging
import os
from typing import Any

from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QGuiApplication

from struturaai import __version__
from struturaai.core.ai.functions import FUNCTIONS
from struturaai.core.ai.functions import label as function_label
from struturaai.ui.core_link import CoreLink
from struturaai.ui.listmodel import DictListModel

log = logging.getLogger(__name__)


def _err_text(err) -> str:
    return getattr(err, "message", None) or str(err)


class AppController(QObject):
    settingsChanged = Signal()
    themeChanged = Signal()
    infoChanged = Signal()
    toast = Signal(str, str)  # tipo ('info'|'error'), texto

    def __init__(self, link: CoreLink) -> None:
        super().__init__()
        self._link = link
        self._settings: dict[str, Any] = {}
        self._info: dict[str, Any] = {}
        self._system_dark = False
        link.ready.connect(self._load)
        link.event.connect(self._on_event)
        hints = QGuiApplication.styleHints()
        self._hints = hints
        self._update_system_scheme()
        hints.colorSchemeChanged.connect(self._update_system_scheme)

    def _update_system_scheme(self, *_: Any) -> None:
        from PySide6.QtCore import Qt

        self._system_dark = self._hints.colorScheme() == Qt.ColorScheme.Dark
        self.themeChanged.emit()

    def _load(self) -> None:
        self._link.call("settings.get", None, self._apply_settings)
        self._link.call("system.info", None, self._apply_info)

    def _apply_settings(self, value, err) -> None:
        if err:
            self.toast.emit("error", _err_text(err))
            return
        self._settings = value
        self.settingsChanged.emit()
        self.themeChanged.emit()

    def _apply_info(self, value, err) -> None:
        if not err:
            self._info = value
            self.infoChanged.emit()

    def _on_event(self, name: str, data: dict) -> None:
        if name == "settings.changed":
            self._settings = data["values"]
            self.settingsChanged.emit()
            self.themeChanged.emit()
        elif name == "backup.created" and data.get("reason") == "manual":
            self.toast.emit("info", "Backup criado")

    # ------------------------------------------------------------------ propriedades
    def _get_settings(self) -> dict:
        return self._settings

    settings = Property("QVariantMap", _get_settings, notify=settingsChanged)

    def _get_dark(self) -> bool:
        theme = self._settings.get("ui.theme", "system")
        return self._system_dark if theme == "system" else theme == "dark"

    dark = Property(bool, _get_dark, notify=themeChanged)

    def _get_info(self) -> dict:
        return self._info

    info = Property("QVariantMap", _get_info, notify=infoChanged)

    def _get_version(self) -> str:
        return __version__

    version = Property(str, _get_version, constant=True)

    def _get_link(self) -> QObject:
        return self._link

    core = Property(QObject, _get_link, constant=True)

    # ------------------------------------------------------------------ ações
    @Slot(str, "QVariant")
    def setSetting(self, key: str, value: Any) -> None:
        self.setSettings({key: value})

    @Slot("QVariantMap")
    def setSettings(self, values: dict) -> None:
        def done(v, err) -> None:
            if err:
                self.toast.emit("error", _err_text(err))
                self.settingsChanged.emit()  # devolve os campos ao valor salvo
            else:
                self._settings = v
                self.settingsChanged.emit()
                self.themeChanged.emit()

        self._link.call("settings.set", {"values": dict(values)}, done)

    @Slot()
    def openDataFolder(self) -> None:
        path = self._info.get("data_dir")
        if path and os.path.isdir(path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    @Slot()
    def openLogsFolder(self) -> None:
        path = self._info.get("data_dir")
        if path:
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.join(path, "logs")))


class OllamaController(QObject):
    changed = Signal()
    testResult = Signal(bool, str)
    modelDetails = Signal("QVariantMap")

    def __init__(self, link: CoreLink, app: AppController) -> None:
        super().__init__()
        self._link = link
        self._app = app
        self._status: dict[str, Any] = {"state": "checking", "version": "", "base_url": "", "error": ""}
        self._models: list[dict] = []
        self._running: list[dict] = []
        self._refreshing = False
        link.ready.connect(self._load)
        link.event.connect(self._on_event)

    def _load(self) -> None:
        self._link.call("ollama.status", None, self._apply)

    def _apply(self, value, err) -> None:
        self._refreshing = False
        if err:
            self.changed.emit()
            return
        self._status = value["status"]
        self._models = value["models"]
        self._running = value["running"]
        self.changed.emit()

    def _on_event(self, name: str, data: dict) -> None:
        if name == "ollama.status":
            self._status = data
            self.changed.emit()
        elif name == "ollama.models":
            self._models, self._running = data["models"], data["running"]
            self.changed.emit()

    @Property(str, notify=changed)
    def state(self) -> str:
        return self._status.get("state", "")

    @Property(str, notify=changed)
    def version(self) -> str:
        return self._status.get("version", "")

    @Property(str, notify=changed)
    def baseUrl(self) -> str:
        return self._status.get("base_url", "")

    @Property(str, notify=changed)
    def error(self) -> str:
        return self._status.get("error", "")

    @Property("QVariantList", notify=changed)
    def models(self) -> list:
        return self._models

    @Property("QStringList", notify=changed)
    def modelNames(self) -> list:
        """Modelos que conversam (modelos só de embeddings ficam de fora)."""
        return [m["name"] for m in self._models
                if not m.get("capabilities") or "completion" in m["capabilities"]]

    @Property("QVariantList", notify=changed)
    def running(self) -> list:
        return self._running

    @Property(bool, notify=changed)
    def refreshing(self) -> bool:
        return self._refreshing

    @Slot()
    def refresh(self) -> None:
        self._refreshing = True
        self.changed.emit()
        self._link.call("ollama.refresh", None, self._apply)

    @Slot(str)
    def test(self, url: str) -> None:
        def done(v, err) -> None:
            if err:
                self.testResult.emit(False, _err_text(err))
            elif v["ok"]:
                self.testResult.emit(True, f"Conectado: Ollama {v['version']}, {v['model_count']} modelo(s)")
            else:
                self.testResult.emit(False, v["error"])

        self._link.call("ollama.test", {"url": url}, done)

    @Slot(str)
    def unload(self, model: str) -> None:
        self._link.call("ollama.unload", {"model": model},
                        lambda v, e: self._app.toast.emit("error", _err_text(e)) if e else None)

    @Slot(str)
    def details(self, model: str) -> None:
        self._link.call("ollama.show", {"model": model},
                        lambda v, e: self.modelDetails.emit(v) if not e else None)


class ChatController(QObject):
    currentChanged = Signal()
    streamingChanged = Signal()
    modelChanged = Signal()
    functionChanged = Signal()
    scrollToEnd = Signal()

    def __init__(self, link: CoreLink, app: AppController, ollama: OllamaController) -> None:
        super().__init__()
        self._link = link
        self._app = app
        self._ollama = ollama
        self.conversations = DictListModel(
            ["id", "title", "pinned", "created_at", "updated_at", "last_message_at", "message_count", "space_id",
             "space_title"])
        self.messages = DictListModel(
            ["id", "role", "content", "status", "model_name", "token_in", "token_out", "error", "thinking",
             "created_at", "function", "function_label", "routed_by", "tools", "fallback_reason", "route_reason",
             "sources"])
        self._current = ""
        self._stream_id = ""
        self._model_override = ""
        self._function = ""
        self._pending_text = ""
        self._new_space = ("", "")   # espaço da próxima conversa nova (id, nome)
        link.ready.connect(self._load)
        link.event.connect(self._on_event)
        app.settingsChanged.connect(self.modelChanged)
        ollama.changed.connect(self.modelChanged)

    # ------------------------------------------------------------------ propriedades
    @Property(QObject, constant=True)
    def conversationModel(self) -> QObject:
        return self.conversations

    @Property(QObject, constant=True)
    def messageModel(self) -> QObject:
        return self.messages

    @Property(str, notify=currentChanged)
    def currentId(self) -> str:
        return self._current

    @Property(str, notify=currentChanged)
    def currentSpaceId(self) -> str:
        c = self.conversations.get(self._current) if self._current else None
        return (c.get("space_id") or "") if c else self._new_space[0]

    @Property(str, notify=currentChanged)
    def currentSpaceTitle(self) -> str:
        c = self.conversations.get(self._current) if self._current else None
        return (c.get("space_title") or "") if c else self._new_space[1]

    @Slot(str, str)
    def newConversationIn(self, space_id: str, title: str) -> None:
        """Conversa nova dentro de um espaço (a IA prioriza o contexto dele)."""
        self.newConversation()
        self._new_space = (space_id, title)
        self.currentChanged.emit()

    @Slot(str, str)
    def moveToSpace(self, space_id: str, title: str) -> None:
        if not self._current:
            self._new_space = (space_id, title if space_id else "")
            self.currentChanged.emit()
            return
        self._link.call("conversations.set_space", {"id": self._current, "space_id": space_id or None},
                        lambda v, e: self._app.toast.emit("error", _err_text(e)) if e else None)

    @Property(str, notify=currentChanged)
    def currentTitle(self) -> str:
        c = self.conversations.get(self._current)
        return c["title"] if c else ""

    @Property(bool, notify=streamingChanged)
    def streaming(self) -> bool:
        return bool(self._stream_id)

    @Property(str, notify=modelChanged)
    def model(self) -> str:
        """Modelo para exibição: escolha manual > modelo padrão (cada função pode usar outro)."""
        if self._model_override:
            return self._model_override
        return self._app.settings.get("ollama.default_model", "") if self._app.settings else ""

    @Property(str, notify=modelChanged)
    def modelOverride(self) -> str:
        """Modelo escolhido manualmente na conversa ('' = o modelo configurado para cada função)."""
        return self._model_override

    @Property(bool, notify=modelChanged)
    def modelAvailable(self) -> bool:
        if self._model_override:
            return self._model_override in self._ollama.modelNames
        return len(self._ollama.modelNames) > 0

    @Property(str, notify=functionChanged)
    def function(self) -> str:
        """Função escolhida manualmente ('' = escolha automática pela intenção)."""
        return self._function

    @Property("QVariantList", constant=True)
    def functions(self) -> list:
        return [{"code": f.code, "label": f.label, "description": f.description} for f in FUNCTIONS]

    # ------------------------------------------------------------------ eventos do Core
    def _load(self) -> None:
        self._stream_id = ""
        self.streamingChanged.emit()
        self._link.call("conversations.list", None,
                        lambda v, e: self._loaded_list(v) if not e else None)

    def _loaded_list(self, items: list) -> None:
        self.conversations.set_items(items)
        if self._current and self.conversations.get(self._current):
            self.open(self._current)
        else:
            self._current = ""
            self.messages.set_items([])
        self.currentChanged.emit()

    def _on_event(self, name: str, data: dict) -> None:
        if name == "conversation.changed":
            conv = data["conversation"]
            if self.conversations.update(conv["id"], conv):
                i = self.conversations.index_of(conv["id"])
                self.conversations.move(i, 0) if conv.get("last_message_at") else None
            else:
                self.conversations.insert(0, conv)
            if conv["id"] == self._current:
                self.currentChanged.emit()
        elif name == "conversation.deleted":
            self.conversations.remove(data["id"])
            if data["id"] == self._current:
                self._current = ""
                self.messages.set_items([])
                self.currentChanged.emit()
        elif data.get("conversation_id") != self._current:
            return
        elif name == "chat.delta":
            m = self.messages.get(data["message_id"])
            if m is not None:
                self.messages.update(data["message_id"], {
                    "content": data["content"] if data.get("replace") else m["content"] + data["content"],
                    "thinking": (m.get("thinking") or "") + data["thinking"],
                })
                self.scrollToEnd.emit()
        elif name == "chat.routed":
            self.messages.update(data["message_id"], {
                "function": data["function"], "function_label": data["function_label"],
                "routed_by": data["routed_by"], "model_name": data["model"],
                "fallback_reason": data.get("fallback_reason") or "",
            })
        elif name == "chat.sources":
            self.messages.update(data["message_id"], {"sources": data.get("sources") or []})
        elif name == "chat.tool":
            m = self.messages.get(data["message_id"])
            if m is not None:
                tools = [t for t in (m.get("tools") or []) if t.get("status") != "running"]
                entry = {k: data.get(k) for k in ("name", "label", "status", "operation_id", "error")}
                entry["label"] = entry["label"] or "Usando ferramenta…"
                self.messages.update(data["message_id"], {"tools": tools + [entry]})
                self.scrollToEnd.emit()
        elif name == "chat.done":
            msg = self._flatten(data["message"])
            if not self.messages.update(msg["id"], msg):
                self.messages.append(msg)
            if data["stream_id"] == self._stream_id:
                self._stream_id = ""
                self.streamingChanged.emit()
            if msg["status"] == "error":
                self._app.toast.emit("error", msg["error"] or "Erro ao gerar a resposta")
            self.scrollToEnd.emit()

    @staticmethod
    def _flatten(m: dict) -> dict:
        out = dict(m)
        out["thinking"] = (m.get("meta") or {}).get("thinking", "")
        out["model_name"] = m.get("model") or ""  # "model" é palavra reservada nos delegates do QML
        meta = m.get("meta") or {}
        out["function"] = m.get("function") or ""
        out["function_label"] = function_label(m.get("function"))
        out["routed_by"] = m.get("routed_by") or ""
        out["tools"] = meta.get("tools") or []
        out["fallback_reason"] = (meta.get("fallback") or {}).get("reason", "")
        out["route_reason"] = (meta.get("route") or {}).get("reason", "")
        out["sources"] = meta.get("sources") or []
        return out

    # ------------------------------------------------------------------ ações
    @Slot(str)
    def open(self, cid: str) -> None:
        self._current = cid
        self.currentChanged.emit()

        def done(v, err) -> None:
            if err or cid != self._current:
                return
            self.messages.set_items([self._flatten(m) for m in v])
            streaming = [m for m in v if m["status"] == "streaming"]
            self._stream_id = f"{cid}:{streaming[-1]['id']}" if streaming else ""
            self.streamingChanged.emit()
            self.scrollToEnd.emit()

        self._link.call("conversations.messages", {"id": cid}, done)

    @Slot()
    def newConversation(self) -> None:
        """Abre uma conversa em branco; ela só é criada no banco ao enviar a primeira mensagem."""
        self._current = ""
        self._stream_id = ""
        self._new_space = ("", "")
        self.messages.set_items([])
        self.currentChanged.emit()
        self.streamingChanged.emit()

    @Slot(str)
    def setModel(self, model: str) -> None:
        self._model_override = model
        self.modelChanged.emit()

    @Slot(str)
    def setFunction(self, code: str) -> None:
        self._function = code
        self.functionChanged.emit()

    @Slot(str, result=bool)
    def send(self, text: str) -> bool:
        text = text.strip()
        if not text or self._stream_id:
            return False
        params: dict[str, Any] = {"text": text}
        if self._model_override:
            params["model"] = self._model_override
        if self._function:
            params["function"] = self._function
        if self._current:
            params["conversation_id"] = self._current
        elif self._new_space[0]:
            params["space_id"] = self._new_space[0]

        def done(v, err) -> None:
            if err:
                self._app.toast.emit("error", _err_text(err))
                return
            cid = v["conversation_id"]
            if cid != self._current:
                self._current = cid
                self.messages.set_items([])
                self.currentChanged.emit()
            for m in (v["user_message"], v["assistant_message"]):
                if self.messages.get(m["id"]) is None:
                    self.messages.append(self._flatten(m))
            self._stream_id = v["stream_id"]
            self.streamingChanged.emit()
            self.scrollToEnd.emit()

        self._link.call("chat.send", params, done)
        return True

    @Slot()
    def stop(self) -> None:
        if self._stream_id:
            self._link.call("chat.cancel", {"stream_id": self._stream_id}, None)

    @Slot(str, str)
    def rename(self, cid: str, title: str) -> None:
        self._link.call("conversations.rename", {"id": cid, "title": title},
                        lambda v, e: self._app.toast.emit("error", _err_text(e)) if e else None)

    @Slot(str)
    def remove(self, cid: str) -> None:
        self._link.call("conversations.delete", {"id": cid},
                        lambda v, e: self._app.toast.emit("error", _err_text(e)) if e else None)


class BackupController(QObject):
    changed = Signal()

    def __init__(self, link: CoreLink, app: AppController) -> None:
        super().__init__()
        self._link = link
        self._app = app
        self._items: list[dict] = []
        self._busy = False
        link.ready.connect(self.reload)
        link.event.connect(lambda n, d: self.reload() if n == "backup.created" else None)

    @Property("QVariantList", notify=changed)
    def items(self) -> list:
        return self._items

    @Property(bool, notify=changed)
    def busy(self) -> bool:
        return self._busy

    @Slot()
    def reload(self) -> None:
        def done(v, err) -> None:
            if not err:
                self._items = v
                self.changed.emit()

        self._link.call("backup.list", None, done)

    @Slot()
    def create(self) -> None:
        self._busy = True
        self.changed.emit()

        def done(v, err) -> None:
            self._busy = False
            self.changed.emit()
            if err:
                self._app.toast.emit("error", _err_text(err))

        self._link.call("backup.create", None, done)
