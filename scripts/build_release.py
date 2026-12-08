"""Gera a versão para distribuir: pasta do app (PyInstaller), teste do pacote e instalador (Inno Setup).

    uv run python scripts/build_release.py              # pacote + teste + instalador (se o Inno Setup existir)
    uv run python scripts/build_release.py --skip-build # só testa o pacote já gerado

O teste do pacote abre o StruturaAI.exe com uma pasta de dados temporária, espera o Core ficar pronto
e confere que não houve erro de QML nem do Core. Nada é enviado para a internet.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "build" / "dist" / "StruturaAI"
ERRORS = ("Traceback", "ERROR", "TypeError", "ReferenceError", "is not a type", "failed to load",
          "Cannot read property", "Unable to assign")


def version() -> str:
    sys.path.insert(0, str(ROOT / "src"))
    from struturaai import __version__

    return __version__


def build() -> None:
    subprocess.run([sys.executable, "-m", "PyInstaller", str(ROOT / "packaging" / "struturaai.spec"), "--noconfirm",
                    "--distpath", str(ROOT / "build" / "dist"), "--workpath", str(ROOT / "build" / "work")],
                   check=True, cwd=ROOT)


def smoke(timeout: float = 60.0) -> None:
    """Abre o app empacotado numa pasta de dados vazia e confere que tudo sobe sem erro."""
    exe = DIST / "StruturaAI.exe"
    if not exe.exists():
        raise SystemExit(f"pacote não encontrado: {exe}")
    data = Path(tempfile.mkdtemp(prefix="struturaai-smoke-"))
    env = {**os.environ, "STRUTURAAI_DATA_DIR": str(data)}
    proc = subprocess.Popen([str(exe), "--minimized"], env=env)
    try:
        core_log = data / "logs" / "core.log"
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if core_log.exists() and "cliente conectado" in core_log.read_text("utf-8", "replace"):
                break
            if proc.poll() is not None:
                raise SystemExit(f"o app fechou sozinho (código {proc.returncode})")
            time.sleep(0.5)
        else:
            raise SystemExit("o Core não ficou pronto a tempo")
        time.sleep(4)    # deixa a interface carregar todas as telas
        problems = []
        for log in (data / "logs").glob("*.log"):
            for line in log.read_text("utf-8", "replace").splitlines():
                if any(e in line for e in ERRORS):
                    problems.append(f"{log.name}: {line}")
        migrations = len(list((ROOT / "src" / "struturaai" / "core" / "db" / "migrations").glob("*.sql")))
        if f"migrações aplicadas: [{', '.join(str(i) for i in range(1, migrations + 1))}]" not in \
                core_log.read_text("utf-8", "replace"):
            problems.append("nem todas as migrações foram aplicadas")
        if problems:
            raise SystemExit("problemas no pacote:\n" + "\n".join(problems))
        print(f"pacote OK: Core pronto, {migrations} migrações, sem erros nos registros")
    finally:
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
        time.sleep(1)
        shutil.rmtree(data, ignore_errors=True)


def find_iscc() -> Path | None:
    for base in (os.environ.get("LOCALAPPDATA", ""), os.environ.get("ProgramFiles(x86)", ""),
                 os.environ.get("ProgramFiles", "")):
        for sub in (r"Programs\Inno Setup 6", "Inno Setup 6"):
            p = Path(base) / sub / "ISCC.exe"
            if base and p.exists():
                return p
    found = shutil.which("iscc")
    return Path(found) if found else None


def installer() -> Path | None:
    iscc = find_iscc()
    if iscc is None:
        print("Inno Setup 6 não encontrado: instalador não gerado (o pacote em build/dist já funciona).")
        return None
    v = version()
    subprocess.run([str(iscc), f"/DAppVersion={v}", f"/DDistDir={DIST}", str(ROOT / "packaging" / "struturaai.iss")],
                   check=True, cwd=ROOT / "packaging")
    out = ROOT / "build" / "installer" / f"STRUTURAAI-Setup-{v}.exe"
    print(f"instalador: {out} ({out.stat().st_size / 1e6:.0f} MB)")
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-build", action="store_true")
    ap.add_argument("--no-installer", action="store_true")
    args = ap.parse_args()
    if not args.skip_build:
        build()
    smoke()
    if not args.no_installer:
        installer()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
