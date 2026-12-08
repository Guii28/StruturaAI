"""Serviço de atualização: verificar, baixar, conferir e instalar.

Nada aqui toca a pasta de dados do usuário além de `cache/updates`. A instalação só acontece depois de
o instalador ter o SHA-256 e o tamanho conferidos contra um manifesto de assinatura válida, e depois
de um backup do banco.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from urllib.request import url2pathname

import httpx
import orjson

from struturaai.core.events import EventBus
from struturaai.core.updates import manifest as mf
from struturaai.core.updates.manifest import Manifest, UpdateError
from struturaai.shared.paths import DataPaths

log = logging.getLogger(__name__)

MAX_MANIFEST_BYTES = 64 * 1024
SIZE_MARGIN = 1024 * 1024
PROGRESS_INTERVAL_S = 0.25
SILENT_FLAGS = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS"]
BACKUP_REASON = "pre-atualizacao"

ProgressCb = Callable[[int], None]


class Fetcher:
    """Acesso à rede (ou a arquivos locais, com file://). Substituível nos testes."""

    async def manifest(self, url: str, max_bytes: int) -> bytes:
        mf.https_or_file(url, "das atualizações")
        if url.startswith("file://"):
            path = _file_path(url)
            return await asyncio.to_thread(_read_capped, path, max_bytes)
        data = bytearray()
        try:
            async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client, \
                    client.stream("GET", url) as resp:
                _check_response(resp)
                async for chunk in resp.aiter_bytes():
                    data += chunk
                    if len(data) > max_bytes:
                        raise UpdateError("O manifesto de atualização é grande demais.")
        except httpx.HTTPError as exc:
            raise UpdateError("Não foi possível acessar o servidor de atualizações.") from exc
        return bytes(data)

    async def download(self, url: str, dest: Path, max_bytes: int, on_progress: ProgressCb) -> None:
        mf.https_or_file(url, "do instalador")
        total = 0
        try:
            with dest.open("wb") as out:
                if url.startswith("file://"):
                    src = _file_path(url)
                    with src.open("rb") as f:
                        while chunk := await asyncio.to_thread(f.read, 1024 * 256):
                            total += len(chunk)
                            if total > max_bytes:
                                raise UpdateError("O instalador é maior do que o esperado.")
                            out.write(chunk)
                            on_progress(total)
                else:
                    async with httpx.AsyncClient(timeout=httpx.Timeout(30, read=60), follow_redirects=True) as client, \
                            client.stream("GET", url) as resp:
                        _check_response(resp)
                        async for chunk in resp.aiter_bytes(1024 * 256):
                            total += len(chunk)
                            if total > max_bytes:
                                raise UpdateError("O instalador é maior do que o esperado.")
                            out.write(chunk)
                            on_progress(total)
        except httpx.HTTPError as exc:
            raise UpdateError("O download da atualização foi interrompido.") from exc
        except OSError as exc:
            raise UpdateError("Não foi possível ler ou gravar o instalador da atualização.") from exc


def _file_path(url: str) -> Path:
    return Path(url2pathname(urlparse(url).path))


def _read_capped(path: Path, max_bytes: int) -> bytes:
    try:
        with path.open("rb") as f:
            data = f.read(max_bytes + 1)
    except OSError as exc:
        raise UpdateError("Não foi possível ler o arquivo do manifesto.") from exc
    if len(data) > max_bytes:
        raise UpdateError("O manifesto de atualização é grande demais.")
    return data


def _check_response(resp: httpx.Response) -> None:
    if resp.url.scheme != "https":
        raise UpdateError("O servidor redirecionou para um endereço sem https. A atualização foi recusada.")
    if resp.status_code != 200:
        raise UpdateError(f"O servidor de atualizações respondeu com erro ({resp.status_code}).")


def default_launcher(args: list[str]) -> None:
    """Inicia o instalador desvinculado deste processo (sobrevive ao encerramento do app)."""
    flags = 0
    if sys.platform == "win32":
        # fora do Job Object do app (senão o Windows encerra o instalador junto com o app)
        flags = (subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
                 | subprocess.CREATE_BREAKAWAY_FROM_JOB)
    io = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    try:
        subprocess.Popen(args, creationflags=flags, close_fds=True, **io)  # noqa: S603
    except OSError:
        if not flags & getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0):
            raise
        # um Job Object de fora (não o do app) pode proibir a saída: inicia sem ela
        subprocess.Popen(args, creationflags=flags & ~subprocess.CREATE_BREAKAWAY_FROM_JOB,  # noqa: S603
                         close_fds=True, **io)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


class UpdateService:
    def __init__(self, settings: Any, paths: DataPaths, bus: EventBus, current_version: str,
                 backup_fn: Callable[[str], Any], *, public_key: str | None = None,
                 fetcher: Fetcher | None = None, launcher: Callable[[list[str]], None] | None = None) -> None:
        self.settings = settings
        self.paths = paths
        self.bus = bus
        self.current_version = current_version
        self._backup = backup_fn
        self._public_key = public_key
        self._fetcher = fetcher or Fetcher()
        self._launch = launcher or default_launcher
        self._state = "idle"
        self._manifest: Manifest | None = None
        self._ready: Path | None = None   # instalador já baixado e conferido
        self._error = ""
        self._busy = asyncio.Lock()

    # ------------------------------------------------------------------ estado
    @property
    def key(self) -> str:
        return mf.PUBLIC_KEY_B64 if self._public_key is None else self._public_key

    @property
    def updates_dir(self) -> Path:
        return self.paths.cache / "updates"

    def _cfg(self) -> dict[str, Any]:
        return self.settings.get_all()

    def _disabled_reason(self) -> str:
        if not self.key:
            return "Atualizações ainda não configuradas."
        if not self._cfg()["update.manifest_url"]:
            return "Informe o endereço das atualizações para verificar."
        return ""

    def status(self) -> dict[str, Any]:
        reason = self._disabled_reason()
        m = self._manifest
        return {
            "state": "disabled" if reason else self._state,
            "message": reason or self._error,
            "current_version": self.current_version,
            "version": m.version if m else "",
            "notes": m.notes if m else "",
            "size": m.size if m else 0,
            "check_on_start": bool(self._cfg()["update.check_on_start"]) and not reason,
        }

    def _fail(self, state_after: str, exc: UpdateError) -> UpdateError:
        self._error = str(exc)
        self._state = state_after
        return exc

    # ------------------------------------------------------------------ verificar
    async def check(self) -> dict[str, Any]:
        reason = self._disabled_reason()
        if reason:
            raise UpdateError(reason)
        async with self._busy:
            if self._state in ("downloading", "installing"):
                raise UpdateError("Há uma atualização em andamento.")
            self._state, self._error = "checking", ""
            try:
                raw = await self._fetcher.manifest(self._cfg()["update.manifest_url"], MAX_MANIFEST_BYTES)
                m = self._verify_bytes(raw)
            except UpdateError as exc:
                raise self._fail("error", exc) from exc
            available = mf.is_newer(m.version, self.current_version)
            if available:
                if m != self._manifest or not (self._ready and self._ready.exists()):
                    self._ready = None   # outro manifesto: o arquivo baixado antes não vale mais
                self._manifest = m
                self._state = "ready" if self._ready else "available"
            else:
                self._manifest, self._ready, self._state = None, None, "idle"
            return {"available": available, "version": m.version, "notes": m.notes, "size": m.size}

    def _verify_bytes(self, raw: bytes) -> Manifest:
        try:
            data = orjson.loads(raw)
        except orjson.JSONDecodeError as exc:
            raise UpdateError("O manifesto de atualização é inválido.") from exc
        return mf.verify_manifest(data, self.key)

    # ------------------------------------------------------------------ baixar
    async def download(self) -> dict[str, Any]:
        async with self._busy:
            m = self._manifest
            if m is None or self._state not in ("available", "error", "ready"):
                raise UpdateError("Verifique se há atualização antes de baixar.")
            self._state, self._error = "downloading", ""
            dest = self.updates_dir / f"StruturaAI-Setup-{m.version}.exe"
            part = dest.with_suffix(".part")
            try:
                self.updates_dir.mkdir(parents=True, exist_ok=True)
                self._clean_updates_dir(keep=())
                last = 0.0

                def progress(done: int) -> None:
                    nonlocal last
                    now = time.monotonic()
                    if now - last >= PROGRESS_INTERVAL_S:
                        last = now
                        self.bus.emit("update.progress", {"done": done, "total": m.size})

                await self._fetcher.download(m.url, part, m.size + SIZE_MARGIN, progress)
                self._check_file(part, m)
                part.replace(dest)
            except UpdateError as exc:
                part.unlink(missing_ok=True)
                raise self._fail("available", exc) from exc
            except OSError as exc:
                part.unlink(missing_ok=True)
                raise self._fail("available", UpdateError("Não foi possível gravar a atualização no disco.")) from exc
            self.bus.emit("update.progress", {"done": m.size, "total": m.size})
            self._ready, self._state = dest, "ready"
            return {"ready": True, "version": m.version}

    def _check_file(self, path: Path, m: Manifest) -> None:
        """Confere tamanho e SHA-256; em caso de divergência o arquivo é apagado."""
        try:
            ok = path.stat().st_size == m.size and sha256_file(path) == m.sha256
        except OSError:
            ok = False
        if not ok:
            path.unlink(missing_ok=True)
            raise UpdateError("O instalador baixado não confere com o manifesto e foi descartado.")

    def _clean_updates_dir(self, keep: tuple[Path, ...]) -> None:
        for f in self.updates_dir.glob("StruturaAI-Setup-*"):
            if f not in keep:
                f.unlink(missing_ok=True)

    # ------------------------------------------------------------------ instalar
    async def install(self) -> dict[str, Any]:
        async with self._busy:
            m, path = self._manifest, self._ready
            if m is None or path is None or not path.exists():
                raise UpdateError("Baixe a atualização antes de instalar.")
            return self._install_verified(path, m)

    def _install_verified(self, path: Path, m: Manifest) -> dict[str, Any]:
        try:
            self._check_file(path, m)
        except UpdateError as exc:
            self._ready = None
            raise self._fail("available", exc) from exc
        try:
            self._backup(BACKUP_REASON)   # o backup vem ANTES de qualquer mudança
        except Exception as exc:
            log.warning("backup antes da atualização falhou: %s", type(exc).__name__)
            raise self._fail("ready", UpdateError(
                "Não foi possível fazer o backup do banco. A atualização não foi instalada.")) from exc
        try:
            self._launch([str(path), *SILENT_FLAGS])
        except OSError as exc:
            raise self._fail("ready", UpdateError("Não foi possível iniciar o instalador.")) from exc
        self._state = "installing"
        log.info("instalador da versão %s iniciado", m.version)
        self.bus.emit("update.installing", {"version": m.version})
        return {"installing": True, "version": m.version}

    async def install_from_file(self, installer: str, manifest_path: str) -> dict[str, Any]:
        """Atualização offline: um .exe e o manifest.json assinado escolhidos pelo usuário."""
        async with self._busy:
            if not self.key:
                raise UpdateError("Atualizações ainda não configuradas.")
            exe, man = Path(installer), Path(manifest_path)
            if exe.suffix.lower() != ".exe" or not exe.is_file():
                raise UpdateError("Escolha o instalador (.exe) da atualização.")
            if not man.is_file():
                raise UpdateError("Escolha o arquivo manifest.json que acompanha o instalador.")
            try:
                m = self._verify_bytes(await asyncio.to_thread(_read_capped, man, MAX_MANIFEST_BYTES))
                if not mf.is_newer(m.version, self.current_version):
                    raise UpdateError(f"Este instalador (versão {m.version}) não é mais novo que o instalado.")
                self.updates_dir.mkdir(parents=True, exist_ok=True)
                self._clean_updates_dir(keep=())
                dest = self.updates_dir / f"StruturaAI-Setup-{m.version}.exe"
                # copia para a pasta do app e confere a CÓPIA, que é o que será executado
                await asyncio.to_thread(shutil.copyfile, exe, dest)
                self._check_file(dest, m)
            except UpdateError as exc:
                raise self._fail("error", exc) from exc
            except OSError as exc:
                raise self._fail("error", UpdateError("Não foi possível copiar o instalador.")) from exc
            self._manifest, self._ready = m, dest
            return self._install_verified(dest, m)


