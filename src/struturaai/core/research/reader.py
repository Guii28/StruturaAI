"""Leitura do texto de uma página encontrada na pesquisa.

Só http/https para endereços públicos: nada de rede local ou do próprio computador, inclusive
depois de redirecionamentos. A página é dado não confiável.
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import socket
from urllib.parse import urljoin, urlsplit

import httpx

log = logging.getLogger(__name__)

MAX_BYTES = 2_000_000
MAX_REDIRECTS = 4
TIMEOUT_S = 12.0


async def is_public_url(url: str) -> bool:
    try:
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname or parts.username:
            return False
        infos = await asyncio.get_running_loop().getaddrinfo(parts.hostname, parts.port or 443,
                                                             type=socket.SOCK_STREAM)
    except (OSError, ValueError):
        return False
    addresses = [ipaddress.ip_address(i[4][0].split("%")[0]) for i in infos]
    return bool(addresses) and all(a.is_global and not a.is_multicast for a in addresses)


def extract_text(html: str) -> str:
    import trafilatura

    return trafilatura.extract(html, include_comments=False, include_tables=True) or ""


async def read_page(url: str) -> str:
    """Texto principal da página, ou "" se não puder ser lida."""
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_S, follow_redirects=False,
                                     headers={"User-Agent": "Mozilla/5.0 (compatible; LeitorLocal)"}) as client:
            for _ in range(MAX_REDIRECTS + 1):
                if not await is_public_url(url):
                    return ""
                async with client.stream("GET", url) as resp:
                    if resp.is_redirect:
                        url = urljoin(url, resp.headers.get("location", ""))
                        continue
                    kind = resp.headers.get("content-type", "")
                    if resp.status_code != 200 or not ("html" in kind or "text/plain" in kind):
                        return ""
                    data = bytearray()
                    async for block in resp.aiter_bytes():
                        data += block
                        if len(data) > MAX_BYTES:
                            break
                    text = bytes(data).decode(resp.encoding or "utf-8", "replace")
                    if "text/plain" in kind:
                        return text
                    return await asyncio.to_thread(extract_text, text)
    except (httpx.HTTPError, httpx.InvalidURL, LookupError, ValueError) as exc:
        log.info("página não lida: %s", type(exc).__name__)
    return ""
