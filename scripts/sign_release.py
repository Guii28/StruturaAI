"""Assina uma versão do StruturaAI para o atualizador.

  uv run python scripts/sign_release.py keygen [--force]
  uv run python scripts/sign_release.py sign dist/StruturaAI-Setup-0.2.0.exe --version 0.2.0 \
      --url https://exemplo.com/StruturaAI-Setup-0.2.0.exe [--notes "..."] [--out manifest.json]

A chave PRIVADA Ed25519 fica só no Gerenciador de Credenciais do Windows (serviço "StruturaAI-release",
usuário "ed25519"): nunca é gravada em disco nem exibida.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import sys
from datetime import UTC, datetime
from pathlib import Path

import keyring
import orjson
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from struturaai.core.updates.manifest import canonical_bytes  # noqa: E402

SERVICE = "StruturaAI-release"
USER = "ed25519"


def _public_b64(key: Ed25519PrivateKey) -> str:
    raw = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return base64.b64encode(raw).decode()


def _load_key() -> Ed25519PrivateKey:
    stored = keyring.get_password(SERVICE, USER)
    if not stored:
        sys.exit("Nenhuma chave de publicação encontrada. Rode primeiro: sign_release.py keygen")
    return Ed25519PrivateKey.from_private_bytes(base64.b64decode(stored))


def keygen(force: bool) -> None:
    if keyring.get_password(SERVICE, USER) and not force:
        sys.exit("Já existe uma chave de publicação. Use --force para substituí-la "
                 "(os apps já instalados deixarão de aceitar atualizações assinadas pela nova chave).")
    key = Ed25519PrivateKey.generate()
    raw = key.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                            serialization.NoEncryption())
    keyring.set_password(SERVICE, USER, base64.b64encode(raw).decode())
    print("Chave criada no Gerenciador de Credenciais do Windows.")
    print("Chave pública (cole em PUBLIC_KEY_B64, em core/updates/manifest.py):")
    print(_public_b64(key))


def sign(installer: Path, version: str, url: str, notes: str, out: Path) -> None:
    if not installer.is_file():
        sys.exit(f"Instalador não encontrado: {installer}")
    if not (url.startswith("https://") or url.startswith("file://")):   # file:// só para testes locais
        sys.exit("O endereço do instalador precisa começar com https://")
    key = _load_key()
    h = hashlib.sha256()
    with installer.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    fields = {
        "version": version,
        "url": url,
        "sha256": h.hexdigest(),
        "size": installer.stat().st_size,
        "notes": notes,
        "published_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    manifest = {**fields, "signature": base64.b64encode(key.sign(canonical_bytes(fields))).decode()}
    out.write_bytes(orjson.dumps(manifest, option=orjson.OPT_INDENT_2) + b"\n")
    print(f"Manifesto assinado gravado em {out}")
    print(f"SHA-256: {fields['sha256']}  Tamanho: {fields['size']} bytes")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    k = sub.add_parser("keygen", help="cria a chave de publicação")
    k.add_argument("--force", action="store_true", help="substitui uma chave existente")
    s = sub.add_parser("sign", help="gera o manifesto assinado de um instalador")
    s.add_argument("installer", type=Path)
    s.add_argument("--version", required=True)
    s.add_argument("--url", required=True)
    s.add_argument("--notes", default="")
    s.add_argument("--out", type=Path, default=Path("manifest.json"))
    a = ap.parse_args()
    if a.cmd == "keygen":
        keygen(a.force)
    else:
        sign(a.installer, a.version, a.url, a.notes, a.out)


if __name__ == "__main__":
    main()
