"""Manifesto de atualização assinado com Ed25519.

O manifesto é um JSON com versão, endereço do instalador, SHA-256, tamanho e notas, mais o campo
"signature" (Ed25519 em base64) calculado sobre a forma canônica dos demais campos. A chave PÚBLICA
fica embutida no aplicativo; a privada nunca sai do Gerenciador de Credenciais do Windows.
"""

from __future__ import annotations

import base64
import binascii
import re
from dataclasses import asdict, dataclass

import orjson
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

# Chave pública Ed25519 (32 bytes em base64). Vazia = atualizações ainda não configuradas.
PUBLIC_KEY_B64 = "EfLGwDAQMfYSLH6/GXYIJlylL2g/4ciPs56vmANL8q4="

MAX_NOTES = 4000
_SHA = re.compile(r"^[0-9a-f]{64}$")
_VERSION = re.compile(r"^\d+(\.\d+){0,3}([-+.]?[0-9A-Za-z.]+)?$")


class UpdateError(Exception):
    """Falha de atualização, com mensagem pronta para o usuário (pt-BR)."""


@dataclass(frozen=True)
class Manifest:
    version: str
    url: str
    sha256: str
    size: int
    notes: str = ""
    published_at: str = ""

    def canonical_bytes(self) -> bytes:
        return canonical_bytes(asdict(self))


def canonical_bytes(fields: dict) -> bytes:
    return orjson.dumps(fields, option=orjson.OPT_SORT_KEYS)


def version_tuple(version: str) -> tuple[int, ...]:
    """Parte numérica da versão ("1.2.3rc1" -> (1, 2, 3)). Sufixos são ignorados."""
    m = re.match(r"^v?(\d+(?:\.\d+)*)", version.strip())
    if not m:
        raise UpdateError(f"Versão inválida: {version!r}")
    nums = [int(x) for x in m.group(1).split(".")]
    while len(nums) > 1 and nums[-1] == 0:
        nums.pop()
    return tuple(nums)


def is_newer(candidate: str, current: str) -> bool:
    return version_tuple(candidate) > version_tuple(current)


def https_or_file(url: str, what: str) -> str:
    """Só https (ou file:// para testes locais) é aceito."""
    if not isinstance(url, str) or not (url.startswith("https://") or url.startswith("file://")):
        raise UpdateError(f"O endereço {what} precisa começar com https://")
    return url


def sign(fields: dict, private_key) -> str:
    """Assina os campos do manifesto (usado pelo script de publicação e pelos testes)."""
    return base64.b64encode(private_key.sign(canonical_bytes(fields))).decode()


def verify_manifest(data: dict, public_key_b64: str) -> Manifest:
    if not public_key_b64:
        raise UpdateError("As atualizações ainda não estão configuradas neste aplicativo.")
    if not isinstance(data, dict):
        raise UpdateError("O manifesto de atualização é inválido.")
    sig_b64 = data.get("signature")
    if not isinstance(sig_b64, str) or not sig_b64:
        raise UpdateError("O manifesto de atualização não está assinado.")
    fields = {k: v for k, v in data.items() if k != "signature"}
    try:
        key = Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key_b64, validate=True))
        key.verify(base64.b64decode(sig_b64, validate=True), canonical_bytes(fields))
    except (InvalidSignature, binascii.Error, ValueError) as exc:
        raise UpdateError("A assinatura do manifesto de atualização não confere. A atualização foi recusada.") from exc
    return _parse(fields)


def _parse(f: dict) -> Manifest:
    version, url, sha, size = f.get("version"), f.get("url"), f.get("sha256"), f.get("size")
    notes, published = f.get("notes", ""), f.get("published_at", "")
    if not isinstance(version, str) or not _VERSION.match(version):
        raise UpdateError("O manifesto de atualização tem uma versão inválida.")
    if not isinstance(sha, str) or not _SHA.match(sha.lower()):
        raise UpdateError("O manifesto de atualização tem um SHA-256 inválido.")
    if not isinstance(size, int) or isinstance(size, bool) or size <= 0:
        raise UpdateError("O manifesto de atualização tem um tamanho inválido.")
    if not isinstance(notes, str) or not isinstance(published, str) or len(notes) > MAX_NOTES:
        raise UpdateError("O manifesto de atualização tem campos inválidos.")
    version_tuple(version)
    https_or_file(url, "do instalador")
    return Manifest(version, url, sha.lower(), size, notes, published)
