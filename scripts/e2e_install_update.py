"""Teste de ponta a ponta da distribuição: instalar -> usar -> atualizar -> desinstalar, sem perder dados.

    uv run python scripts/e2e_install_update.py
    uv run python scripts/e2e_install_update.py --reuse   # usa os instaladores já gerados

Usa só pastas temporárias (programa e dados), nunca a instalação nem os dados reais. Passos:
1. gera os instaladores da versão atual (A) e de uma versão seguinte (B, só para o teste);
2. cria dados de verdade (um cliente) com o Core;
3. instala A em silêncio, confere que o app abre sobre esses dados e o fecha;
4. inicia o Core INSTALADO dentro de um Job Object (como a interface faz) e pede a atualização pelo RPC:
   verificar -> baixar (file://) -> conferir assinatura e SHA-256 -> backup -> instalador silencioso;
5. fecha o "app"; o instalador precisa sobreviver, instalar B e reabrir o app;
6. confere versão nova, backup "pre-atualizacao", dados intactos; desinstala e confere que os dados ficaram.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


from struturaai import __version__  # noqa: E402
from struturaai.shared.ipc.client import RpcClient  # noqa: E402
from struturaai.shared.ipc.transport import ENV_AUTHKEY, ENV_PIPE, new_authkey, new_pipe_name  # noqa: E402
from struturaai.shared.winproc import KillOnCloseJob  # noqa: E402

SILENT = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"]
VERSION_FILES = (ROOT / "pyproject.toml", ROOT / "src" / "struturaai" / "__init__.py",
                 ROOT / "packaging" / "version_info.txt")


def step(msg: str) -> None:
    print(f"\n== {msg}", flush=True)


def wait(pred, timeout: float, what: str) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if pred():
            return
        time.sleep(1)
    raise SystemExit(f"FALHOU: {what}")


def next_version(v: str) -> str:
    major, minor, patch = (int(x) for x in v.split(".")[:3])
    return f"{major}.{minor}.{patch + 1}"


def build_installer(version: str, reuse: bool = False) -> Path:
    """Gera pacote + instalador; para outra versão, troca o número só durante a geração."""
    out = ROOT / "build" / "installer" / f"STRUTURAAI-Setup-{version}.exe"
    if reuse and out.exists():
        print(f"usando o instalador já gerado: {out.name}")
        return out
    originals = {p: p.read_bytes() for p in VERSION_FILES}
    try:
        if version != __version__:
            old_t, new_t = (tuple(int(x) for x in v.split(".")) + (0,) for v in (__version__, version))
            for p in VERSION_FILES:
                text = p.read_text("utf-8").replace(__version__, version).replace(str(old_t), str(new_t))
                p.write_text(text, "utf-8")
        subprocess.run([sys.executable, str(ROOT / "scripts" / "build_release.py")], check=True, cwd=ROOT)
    finally:
        for p, data in originals.items():
            p.write_bytes(data)
    if not out.exists():
        raise SystemExit(f"instalador não gerado: {out}")
    return out


def app_running(appdir: Path) -> list[int]:
    ps = ("Get-Process | Where-Object { $_.Path -like '" + str(appdir) + "*' } | "
          "ForEach-Object { $_.Id }")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True).stdout
    return [int(x) for x in out.split()]


def kill_app(appdir: Path) -> None:
    for pid in app_running(appdir):
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
    wait(lambda: not app_running(appdir), 20, "o app não fechou")


def file_version(exe: Path) -> str:
    ps = f"(Get-Item '{exe}').VersionInfo.ProductVersion"
    return subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True).stdout.strip()


def log_text(data: Path, name: str) -> str:
    p = data / "logs" / name
    return p.read_text("utf-8", "replace") if p.exists() else ""


def main() -> int:
    reuse = "--reuse" in sys.argv
    v_a, v_b = __version__, next_version(__version__)
    tmp = Path(tempfile.mkdtemp(prefix="struturaai-e2e-"))
    data, appdir = tmp / "dados", tmp / "programa"
    os.environ["STRUTURAAI_DATA_DIR"] = str(data)   # o app instalado e o instalador herdam
    try:
        step(f"gerando instaladores {v_a} e {v_b}")
        inst_b = build_installer(v_b, reuse)
        inst_a = build_installer(v_a, reuse)

        step("criando dados reais com o Core")
        sys.path.insert(0, str(ROOT / "tests"))
        from tests_helpers import Core

        core = Core(data)
        cli = core.call("org.contacts.create", {"type": "organization", "title": "Cliente E2E", "is_client": True})
        core.call("tasks.create", {"values": {"title": "Tarefa que precisa sobreviver"}})
        core.stop()

        step(f"instalando {v_a} em silêncio")
        subprocess.run([str(inst_a), *SILENT, "/NOICONS", "/TASKS=", f"/DIR={appdir}"], check=True, timeout=300)
        assert file_version(appdir / "StruturaAI.exe").startswith(v_a), file_version(appdir / "StruturaAI.exe")
        wait(lambda: "cliente conectado" in log_text(data, "core.log"), 60, "o app instalado não abriu")
        kill_app(appdir)
        print("instalado e aberto sobre os dados existentes")

        step("assinando a atualização (manifesto file://)")
        manifest = tmp / "manifest.json"
        subprocess.run([sys.executable, str(ROOT / "scripts" / "sign_release.py"), "sign", str(inst_b),
                        "--version", v_b, "--url", inst_b.as_uri(), "--notes", "teste de ponta a ponta",
                        "--out", str(manifest)], check=True, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        assert json.loads(manifest.read_text("utf-8"))["signature"]

        step("atualizando pelo Core instalado, dentro de um Job Object como na interface")
        job = KillOnCloseJob()
        pipe, key = new_pipe_name(), new_authkey()
        env = {**os.environ, ENV_PIPE: pipe, ENV_AUTHKEY: key.hex()}
        proc = subprocess.Popen([str(appdir / "struturaai-core.exe"), "--parent-pid", str(os.getpid())], env=env,
                                creationflags=0x08000000)
        assert job.add(proc.pid), "não foi possível pôr o Core no Job Object"
        client = RpcClient(pipe, key)
        client.connect()
        client.call("settings.set", {"values": {"update.manifest_url": manifest.as_uri()}})
        chk = client.call("update.check", timeout=60)
        assert chk.get("available") and chk.get("version") == v_b, chk
        client.call("update.download", timeout=300)
        client.call("update.install", timeout=120)
        print("instalador iniciado; fechando o app (o Job Object encerra o Core)")
        client.close()
        job.close()   # tudo o que ficou dentro do Job morre, como quando a interface fecha
        wait(lambda: proc.poll() is not None, 20, "o Core não fechou com o Job")

        step("esperando o instalador terminar e reabrir o app")
        wait(lambda: file_version(appdir / "StruturaAI.exe").startswith(v_b), 300,
             "a versão nova não foi instalada (o instalador morreu junto com o app?)")
        wait(lambda: bool(app_running(appdir)), 90, "o app não reabriu depois da atualização")
        time.sleep(8)
        kill_app(appdir)

        step("conferindo dados, backup e registros")
        backups = list((data / "backups").glob("*-pre-atualizacao.db"))
        assert backups, "backup antes da atualização não encontrado"
        db = sqlite3.connect(f"file:{data / 'data' / 'struturaai.db'}?mode=ro", uri=True)
        titles = {r[0] for r in db.execute("SELECT title FROM node WHERE deleted_at IS NULL")}
        db.close()
        assert {"Cliente E2E", "Tarefa que precisa sobreviver"} <= titles, titles
        assert cli["id"]
        bad = [ln for ln in log_text(data, "core.log").splitlines() if "ERROR" in ln or "Traceback" in ln]
        assert not bad, bad

        step("desinstalando em silêncio (os dados devem ficar)")
        uninstaller = appdir / "unins000.exe"
        subprocess.run([str(uninstaller), *SILENT], check=True, timeout=300)
        wait(lambda: not (appdir / "StruturaAI.exe").exists(), 120, "a desinstalação não removeu o programa")
        assert (data / "data" / "struturaai.db").exists(), "a desinstalação apagou os dados!"
        print(f"\nOK: instalar {v_a} -> usar -> atualizar para {v_b} (backup + dados intactos) -> desinstalar sem "
              "perder dados")
        return 0
    finally:
        if app_running(appdir):
            kill_app(appdir)
        if (appdir / "unins000.exe").exists():
            subprocess.run([str(appdir / "unins000.exe"), *SILENT], timeout=300)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
