# PyInstaller: pasta única (onedir) com StruturaAI.exe (interface) e struturaai-core.exe (Core).
# Uso: uv run pyinstaller packaging/struturaai.spec --noconfirm   (ou scripts/build_release.py)
# O modo onefile foi descartado no plano: extrai tudo a cada abertura e gera falso positivo de antivírus.

from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

ROOT = Path(SPECPATH).parent
SRC = ROOT / "src"
PKG = SRC / "struturaai"
ICON = str(PKG / "ui" / "assets" / "brand" / "generated" / "app.ico")

# arquivos do próprio app que não são .py
datas = [
    (str(PKG / "ui" / "qml"), "struturaai/ui/qml"),
    (str(PKG / "ui" / "assets"), "struturaai/ui/assets"),
    (str(PKG / "core" / "db" / "migrations"), "struturaai/core/db/migrations"),
]
binaries = []
hidden = []
# bibliotecas com dados ou DLLs que o PyInstaller não acha sozinho
for mod in ("sqlite_vec", "trafilatura", "justext", "faster_whisper", "tzdata", "dateutil"):
    datas += collect_data_files(mod)
for mod in ("ctranslate2", "onnxruntime", "sqlite_vec"):
    binaries += collect_dynamic_libs(mod)
for mod in ("winrt", "keyring.backends", "struturaai"):
    hidden += collect_submodules(mod)

EXCLUDES = ["tkinter", "matplotlib", "IPython", "pytest", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets",
            "PySide6.QtWebEngineQuick", "PySide6.QtPdf", "PySide6.QtQuick3D",
            "PySide6.Qt3DCore", "PySide6.QtCharts", "PySide6.QtDataVisualization"]


def analysis(script: str) -> Analysis:
    return Analysis([str(SRC / "struturaai" / "entrypoints" / script)], pathex=[str(SRC)], binaries=binaries,
                    datas=datas, hiddenimports=hidden, excludes=EXCLUDES, noarchive=False)


ui = analysis("ui_main.py")
core = analysis("core_main.py")

# o app não usa navegador embutido (o grafo é QML nativo): fora o Qt WebEngine (~200 MB)
_DROP = ("webengine", "qt6pdf", "qt6quick3d", "qtquick3d", "qt6charts", "qt6datavisualization")
for a in (ui, core):
    a.binaries = [b for b in a.binaries if not any(k in b[0].lower() for k in _DROP)]
    a.datas = [d for d in a.datas if not any(k in d[0].lower() for k in _DROP)]

ui_exe = EXE(PYZ(ui.pure), ui.scripts, [], exclude_binaries=True, name="StruturaAI", icon=ICON,
             console=False, version=str(ROOT / "packaging" / "version_info.txt"))
core_exe = EXE(PYZ(core.pure), core.scripts, [], exclude_binaries=True, name="struturaai-core", icon=ICON,
               console=False, version=str(ROOT / "packaging" / "version_info.txt"))

COLLECT(ui_exe, ui.binaries, ui.datas, core_exe, core.binaries, core.datas, name="StruturaAI", strip=False,
        upx=False)
