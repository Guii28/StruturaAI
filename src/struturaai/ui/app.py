"""Aplicação de interface: janela principal (QML), supervisor do Core e instância única."""

from __future__ import annotations

import hashlib
import logging
import sys
import time
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QUrl, Slot
from PySide6.QtGui import QFont, QFontDatabase, QGuiApplication, QIcon
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow
from PySide6.QtWidgets import QApplication

from struturaai import APP_NAME, __version__
from struturaai.shared.logging_setup import setup_logging
from struturaai.shared.paths import DataPaths, package_dir, standard_data_dir
from struturaai.ui.ai_controllers import ActionsController, AiController, PermissionsController
from struturaai.ui.calendar_controller import CalendarController
from struturaai.ui.content_controller import ContentController
from struturaai.ui.controllers import AppController, BackupController, ChatController, OllamaController
from struturaai.ui.core_link import CoreLink
from struturaai.ui.documents_controller import DocumentsController
from struturaai.ui.floating.controller import AssistantController
from struturaai.ui.floating.hotkey import GlobalHotkey, default_api
from struturaai.ui.floating.tray import tray_supported
from struturaai.ui.home_controller import HomeController
from struturaai.ui.memory_controller import MemoryController
from struturaai.ui.org_controller import OrgController
from struturaai.ui.platform_win import default_startup_entry, set_app_user_model_id, set_dark_title_bar
from struturaai.ui.tasks_controller import TasksController
from struturaai.ui.updates_controller import UpdatesController
from struturaai.ui.voice_controller import VoiceController

log = logging.getLogger(__name__)

UI_DIR = package_dir() / "ui"
ASSETS = UI_DIR / "assets"
INSTANCE_KEY = "StruturaAI-ui-instance"


def instance_key(root: Path) -> str:
    """Uma instância por pasta de dados: a pasta padrão usa a chave fixa; outra pasta (testes, pacote
    conferido com dados temporários) tem a própria chave e não "encontra" o app aberto do usuário."""
    if root.resolve() == standard_data_dir().resolve():
        return INSTANCE_KEY
    return INSTANCE_KEY + "-" + hashlib.sha1(str(root.resolve()).lower().encode()).hexdigest()[:12]


def load_fonts() -> None:
    for ttf in sorted((ASSETS / "fonts" / "inter").glob("*.ttf")):
        if QFontDatabase.addApplicationFont(str(ttf)) < 0:
            log.warning("fonte não carregada: %s", ttf.name)
    font = QFont("Inter")
    font.setPixelSize(14)
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    QGuiApplication.setFont(font)


class Shell(QObject):
    """Ponte para ações de janela que precisam do Windows."""

    def __init__(self, engine: QQmlApplicationEngine, app_ctrl: AppController) -> None:
        super().__init__()
        self._engine = engine
        self._app = app_ctrl
        app_ctrl.themeChanged.connect(self.apply_title_bar)

    def window(self) -> QQuickWindow | None:
        roots = self._engine.rootObjects()
        return roots[0] if roots and isinstance(roots[0], QQuickWindow) else None

    @Slot()
    def apply_title_bar(self) -> None:
        win = self.window()
        if win is not None:
            set_dark_title_bar(int(win.winId()), self._app.dark)

    @Slot()
    def raise_window(self) -> None:
        win = self.window()
        if win is not None:
            win.show()
            win.raise_()
            win.requestActivate()


class UiRuntime:
    """Tudo o que a interface cria (usado pelo main e pelos testes de interface)."""

    def __init__(self, app, engine, link, shell, instance_server, **controllers) -> None:
        self.app = app
        self.engine = engine
        self.link = link
        self.shell = shell
        self.instance_server = instance_server
        self.controllers = controllers
        for name, ctrl in controllers.items():  # app_ctrl, ollama, chat, backups, ai, ...
            setattr(self, name, ctrl)

    def window(self) -> QQuickWindow | None:
        return self.shell.window()


def build(argv: list[str], data_dir: Path | None = None, single_instance: bool = True) -> UiRuntime | None:
    """Cria a aplicação. Retorna None se outra instância já estava aberta (ela é trazida à frente)."""
    paths = DataPaths(data_dir) if data_dir else DataPaths.default()
    paths.ensure()
    setup_logging(paths.logs, "ui")
    set_app_user_model_id("Strutura.StruturaAI")
    if QGuiApplication.instance() is None:
        QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QGuiApplication.instance() or QApplication(argv)   # QApplication: a bandeja usa QtWidgets
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setOrganizationName("Strutura")
    app.setWindowIcon(QIcon(str(ASSETS / "brand" / "generated" / "app.ico")))

    instance_server = None
    if single_instance:
        # Instância única: uma segunda abertura apenas traz a janela existente para frente.
        key = instance_key(paths.root)
        probe = QLocalSocket()
        probe.connectToServer(key)
        if probe.waitForConnected(300):
            probe.write(b"show")
            probe.waitForBytesWritten(300)
            return None
        QLocalServer.removeServer(key)
        instance_server = QLocalServer()
        instance_server.listen(key)

    load_fonts()
    link = CoreLink(data_dir)
    app_ctrl = AppController(link)
    ollama = OllamaController(link, app_ctrl)
    chat = ChatController(link, app_ctrl, ollama)
    backups = BackupController(link, app_ctrl)
    controllers = {
        "app_ctrl": app_ctrl, "ollama": ollama, "chat": chat, "backups": backups,
        "ai": AiController(link, app_ctrl),
        "permissions": PermissionsController(link, app_ctrl),
        "actions": ActionsController(link, app_ctrl),
        "memory": MemoryController(link, app_ctrl),
        "org": OrgController(link, app_ctrl),
        "voice": VoiceController(link, app_ctrl),
        "tasks": TasksController(link, app_ctrl),
        "calendar": CalendarController(link, app_ctrl),
        "content": ContentController(link, app_ctrl),
        "documents": DocumentsController(link, app_ctrl),
        "home": HomeController(link, app_ctrl),
        "updates": UpdatesController(link, app_ctrl),
    }
    qml_names = {"app_ctrl": "App", "ollama": "Ollama", "chat": "Chat", "backups": "Backups", "ai": "Ai",
                 "permissions": "Permissions", "actions": "Actions", "memory": "Memory", "org": "Org",
                 "voice": "Voice", "tasks": "Tasks", "calendar": "Cal", "content": "Content",
                 "documents": "Documents", "home": "Home",
                 "updates": "Updates"}

    engine = QQmlApplicationEngine()
    engine.addImportPath(str(UI_DIR / "qml"))
    ctx = engine.rootContext()
    ctx.setContextProperty("Core", link)
    for key, ctrl in controllers.items():
        ctx.setContextProperty(qml_names[key], ctrl)
    ctx.setContextProperty("AssetsUrl", QUrl.fromLocalFile(str(ASSETS)).toString())

    # Assistente de desktop. Com tela virtual (testes) nada é registrado no Windows.
    offscreen = QGuiApplication.platformName() == "offscreen"
    tray_visible = tray_supported(offscreen)
    if "--minimized" in argv and not offscreen:
        # no logon, a área de notificação pode demorar alguns segundos para existir
        deadline = time.monotonic() + 15
        while not tray_visible and time.monotonic() < deadline:
            time.sleep(0.5)
            app.processEvents()
            tray_visible = tray_supported(offscreen)
    floating_chat = ChatController(link, app_ctrl, ollama)
    assistant = AssistantController(
        link, app_ctrl, floating_chat, ollama, controllers["actions"], controllers["memory"],
        GlobalHotkey(default_api(offscreen)), default_startup_entry(offscreen),
        ASSETS / "brand" / "generated", tray_visible, app.quit, main_chat=chat)
    controllers.update(assistant=assistant, floating_chat=floating_chat)
    # lembretes viram notificação do Windows pelo ícone da bandeja
    controllers["calendar"].notificationRequested.connect(
        lambda title, body: assistant.tray.icon.showMessage(title, body, assistant.tray.icon.icon(), 10000)
        if assistant.tray.available else None)
    ctx.setContextProperty("Assistant", assistant)
    voice = controllers["voice"]       # a bandeja mostra "ouvindo" enquanto o microfone grava
    voice.changed.connect(lambda: assistant.setListening(voice.state == "recording"))
    ctx.setContextProperty("FloatingChat", floating_chat)
    ctx.setContextProperty("StartHidden", "--minimized" in argv and tray_visible)
    if tray_visible:
        app.setQuitOnLastWindowClosed(False)   # quem decide é o AssistantController
    engine.load(QUrl.fromLocalFile(str(UI_DIR / "qml" / "StruturaAI" / "Main.qml")))
    if not engine.rootObjects():
        raise RuntimeError("falha ao carregar a interface QML")
    shell = Shell(engine, app_ctrl)
    shell.apply_title_bar()
    # A janela flutuante já nasce carregada e oculta, para aparecer na hora.
    engine.load(QUrl.fromLocalFile(str(UI_DIR / "qml" / "StruturaAI" / "FloatingWindow.qml")))
    if len(engine.rootObjects()) < 2:
        raise RuntimeError("falha ao carregar a janela flutuante")
    assistant.attach(engine.rootObjects()[0], engine.rootObjects()[1])
    app.aboutToQuit.connect(assistant.close)
    if instance_server is not None:
        instance_server.newConnection.connect(shell.raise_window)
    link.start()
    app.aboutToQuit.connect(link.shutdown)
    return UiRuntime(app, engine, link, shell, instance_server, **controllers)


def main(argv: list[str] | None = None, data_dir: Path | None = None) -> int:
    try:
        rt = build(argv if argv is not None else sys.argv, data_dir)
    except RuntimeError:
        log.exception("falha ao iniciar a interface")
        return 1
    if rt is None:
        return 0
    code = rt.app.exec()
    log.info("interface encerrada (%s)", code)
    return code
