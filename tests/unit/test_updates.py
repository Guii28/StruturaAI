"""Atualizador: manifesto assinado, download verificado e instalação (rede e processos simulados)."""

from __future__ import annotations

import asyncio
import base64
import hashlib

import orjson
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from struturaai.core.events import EventBus
from struturaai.core.settings_schema import validate_value
from struturaai.core.updates import manifest as mf
from struturaai.core.updates.manifest import UpdateError, verify_manifest
from struturaai.core.updates.service import SILENT_FLAGS, UpdateService
from struturaai.shared.paths import DataPaths

INSTALLER = b"MZ" + b"instalador-falso" * 100


def make_key():
    key = Ed25519PrivateKey.generate()
    raw = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return key, base64.b64encode(raw).decode()


def make_manifest(key, data=INSTALLER, **over):
    fields = {"version": "0.2.0", "url": "https://exemplo.com/setup.exe", "sha256": hashlib.sha256(data).hexdigest(),
              "size": len(data), "notes": "Novidades", "published_at": "2026-12-01T00:00:00Z", **over}
    return {**fields, "signature": mf.sign(fields, key)}


# ------------------------------------------------------------------ manifesto
def test_assina_e_verifica():
    key, pub = make_key()
    m = verify_manifest(make_manifest(key), pub)
    assert m.version == "0.2.0" and m.size == len(INSTALLER)


def test_campo_adulterado_falha():
    key, pub = make_key()
    data = make_manifest(key)
    data["url"] = "https://mal.example/setup.exe"
    with pytest.raises(UpdateError, match="assinatura"):
        verify_manifest(data, pub)


def test_chave_errada_falha():
    key, _ = make_key()
    _, other_pub = make_key()
    with pytest.raises(UpdateError, match="assinatura"):
        verify_manifest(make_manifest(key), other_pub)


def test_sem_assinatura_ou_sem_chave():
    key, pub = make_key()
    data = make_manifest(key)
    del data["signature"]
    with pytest.raises(UpdateError, match="assinado"):
        verify_manifest(data, pub)
    with pytest.raises(UpdateError, match="configuradas"):
        verify_manifest(make_manifest(key), "")


def test_campos_invalidos_mesmo_assinados():
    key, pub = make_key()
    for over in ({"sha256": "xyz"}, {"size": -1}, {"url": "http://exemplo.com/a.exe"}, {"version": "abc"}):
        with pytest.raises(UpdateError):
            verify_manifest(make_manifest(key, **over), pub)


def test_comparacao_de_versao():
    assert mf.is_newer("0.10.0", "0.9.9")
    assert mf.is_newer("1.0.1", "1.0")
    assert not mf.is_newer("1.0.0", "1.0")
    assert not mf.is_newer("0.1.0", "0.1.0")
    assert not mf.is_newer("0.0.9", "0.1.0")


def test_configuracao_so_aceita_https_ou_file():
    assert validate_value("update.manifest_url", "") == ""
    assert validate_value("update.manifest_url", "https://a.com/m.json") == "https://a.com/m.json"
    assert validate_value("update.manifest_url", "file:///C:/m.json").startswith("file://")
    with pytest.raises(ValueError):
        validate_value("update.manifest_url", "http://a.com/m.json")


# ------------------------------------------------------------------ serviço
class FakeSettings:
    def __init__(self, url="https://exemplo.com/manifest.json"):
        self.values = {"update.manifest_url": url, "update.check_on_start": True}

    def get_all(self):
        return dict(self.values)


class FakeFetcher:
    def __init__(self, manifest: dict, data: bytes = INSTALLER):
        self.manifest_bytes = orjson.dumps(manifest)
        self.data = data
        self.downloads = 0

    async def manifest(self, url, max_bytes):
        return self.manifest_bytes

    async def download(self, url, dest, max_bytes, on_progress):
        self.downloads += 1
        if len(self.data) > max_bytes:
            raise UpdateError("O instalador é maior do que o esperado.")
        dest.write_bytes(self.data)
        on_progress(len(self.data))


class Env:
    def __init__(self, tmp_path, manifest_over=None, data=INSTALLER, current="0.1.0", **kw):
        self.key, self.pub = make_key()
        self.paths = DataPaths(tmp_path / "StruturaAI").ensure()
        self.bus = EventBus()
        self.events: list[tuple[str, dict]] = []
        self.bus.subscribe(lambda seq, name, d: self.events.append((name, d)))
        self.calls: list[str] = []
        self.launched: list[list[str]] = []
        self.manifest = make_manifest(self.key, **(manifest_over or {}))
        self.fetcher = FakeFetcher(self.manifest, data)
        self.svc = UpdateService(
            FakeSettings(), self.paths, self.bus, current,
            lambda reason: self.calls.append(f"backup:{reason}"),
            public_key=self.pub, fetcher=self.fetcher,
            launcher=lambda args: (self.calls.append("launch"), self.launched.append(args)), **kw)


def run(coro):
    return asyncio.run(coro)


def test_desativado_sem_chave_ou_sem_endereco(tmp_path):
    env = Env(tmp_path)
    sem_chave = UpdateService(FakeSettings(), env.paths, env.bus, "0.1.0", lambda r: None, public_key="")
    assert sem_chave.status()["state"] == "disabled"
    assert "ainda não configuradas" in sem_chave.status()["message"]
    sem_url = UpdateService(FakeSettings(""), env.paths, env.bus, "0.1.0", lambda r: None, public_key=env.pub)
    assert sem_url.status()["state"] == "disabled"
    with pytest.raises(UpdateError):
        run(sem_chave.check())


def test_check_detecta_versao_nova_e_atual(tmp_path):
    env = Env(tmp_path)
    r = run(env.svc.check())
    assert r == {"available": True, "version": "0.2.0", "notes": "Novidades", "size": len(INSTALLER)}
    assert env.svc.status()["state"] == "available"
    assert run(Env(tmp_path, current="0.2.0").svc.check())["available"] is False


def test_check_recusa_manifesto_adulterado(tmp_path):
    env = Env(tmp_path)
    env.fetcher.manifest_bytes = orjson.dumps({**env.manifest, "size": 1})
    with pytest.raises(UpdateError, match="assinatura"):
        run(env.svc.check())
    assert env.svc.status()["state"] == "error"


def test_download_ok_emite_progresso(tmp_path):
    env = Env(tmp_path)

    async def go():
        await env.svc.check()
        return await env.svc.download()

    assert run(go())["ready"] is True
    assert (env.paths.cache / "updates" / "StruturaAI-Setup-0.2.0.exe").read_bytes() == INSTALLER
    assert ("update.progress", {"done": len(INSTALLER), "total": len(INSTALLER)}) in env.events


def test_sha_divergente_apaga_arquivo(tmp_path):
    env = Env(tmp_path, data=INSTALLER[:-1] + b"X")   # mesmo tamanho, conteúdo diferente
    with pytest.raises(UpdateError, match="descartado"):
        run(_check_download(env))
    assert list((env.paths.cache / "updates").iterdir()) == []


def test_tamanho_acima_do_limite_e_recusado(tmp_path):
    env = Env(tmp_path, data=INSTALLER + b"0" * (3 * 1024 * 1024))
    with pytest.raises(UpdateError, match="maior"):
        run(_check_download(env))
    assert list((env.paths.cache / "updates").iterdir()) == []


async def _check_download(env):
    await env.svc.check()
    await env.svc.download()


def test_install_faz_backup_antes_e_usa_flags_silenciosas(tmp_path):
    env = Env(tmp_path)

    async def go():
        await _check_download(env)
        return await env.svc.install()

    assert run(go())["installing"] is True
    assert env.calls == ["backup:pre-atualizacao", "launch"]
    assert env.launched[0][1:] == SILENT_FLAGS
    assert env.launched[0][0].endswith("StruturaAI-Setup-0.2.0.exe")
    assert ("update.installing", {"version": "0.2.0"}) in env.events


def test_install_sem_download_nao_inicia(tmp_path):
    env = Env(tmp_path)
    with pytest.raises(UpdateError):
        run(env.svc.install())
    assert env.launched == []


def test_instalador_trocado_depois_do_download_nao_inicia(tmp_path):
    env = Env(tmp_path)

    async def go():
        await _check_download(env)
        (env.paths.cache / "updates" / "StruturaAI-Setup-0.2.0.exe").write_bytes(b"MZ-trocado")
        await env.svc.install()

    with pytest.raises(UpdateError, match="não confere"):
        run(go())
    assert env.calls == []   # nem backup nem execução


def test_backup_falho_impede_instalacao(tmp_path):
    env = Env(tmp_path)
    env.svc._backup = lambda reason: (_ for _ in ()).throw(RuntimeError("disco cheio"))

    async def go():
        await _check_download(env)
        await env.svc.install()

    with pytest.raises(UpdateError, match="backup"):
        run(go())
    assert env.launched == []


def test_install_from_file_offline(tmp_path):
    env = Env(tmp_path)
    exe = tmp_path / "setup.exe"
    exe.write_bytes(INSTALLER)
    man = tmp_path / "manifest.json"
    man.write_bytes(orjson.dumps(env.manifest))
    assert run(env.svc.install_from_file(str(exe), str(man)))["installing"] is True
    assert env.calls == ["backup:pre-atualizacao", "launch"]
    assert env.fetcher.downloads == 0
    assert env.launched[0][0].startswith(str(env.paths.cache / "updates"))


def test_install_from_file_recusa_sem_executar(tmp_path):
    env = Env(tmp_path)
    exe = tmp_path / "setup.exe"
    man = tmp_path / "manifest.json"
    man.write_bytes(orjson.dumps(env.manifest))
    exe.write_bytes(INSTALLER + b"!")                       # conteúdo diferente do assinado
    with pytest.raises(UpdateError):
        run(env.svc.install_from_file(str(exe), str(man)))
    exe.write_bytes(INSTALLER)
    man.write_bytes(orjson.dumps({**env.manifest, "notes": "adulterado"}))   # manifesto adulterado
    with pytest.raises(UpdateError, match="assinatura"):
        run(env.svc.install_from_file(str(exe), str(man)))
    old = Env(tmp_path, current="0.3.0")                      # versão antiga (rebaixamento)
    man.write_bytes(orjson.dumps(old.manifest))
    assert env.launched == [] and old.launched == []
    assert env.calls == []


# ------------------------------------------------------------------ rede real (somente file:// e recusas)
def test_fetcher_recusa_http_e_le_file(tmp_path):
    from struturaai.core.updates.service import Fetcher

    f = Fetcher()
    with pytest.raises(UpdateError, match="https"):
        run(f.manifest("http://exemplo.com/m.json", 1000))
    with pytest.raises(UpdateError, match="https"):
        run(f.download("http://exemplo.com/a.exe", tmp_path / "a", 1000, lambda n: None))
    m = tmp_path / "m.json"
    m.write_bytes(b"x" * 100)
    assert run(f.manifest(m.as_uri(), 1000)) == b"x" * 100
    with pytest.raises(UpdateError, match="grande"):
        run(f.manifest(m.as_uri(), 50))
    dest = tmp_path / "out"
    run(f.download(m.as_uri(), dest, 1000, lambda n: None))
    assert dest.read_bytes() == b"x" * 100
    with pytest.raises(UpdateError, match="maior"):
        run(f.download(m.as_uri(), dest, 50, lambda n: None))
