"""Pesquisa pelo DuckDuckGo: gratuita, sem chave, sem conta e sem nada rodando no computador.

Usa a página HTML sem JavaScript (`html.duckduckgo.com`), que não é uma API oficial: o DuckDuckGo
pode mudar a página ou pedir verificação. Nesse caso a pesquisa falha com um aviso; nunca se tenta
contornar a verificação.
"""

from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

import httpx

from struturaai.core.research.provider import SearchError, SearchResult

URL = "https://html.duckduckgo.com/html/"
TIMEOUT_S = 12.0
REGION = "br-pt"


class DuckDuckGo:
    code, label = "duckduckgo", "DuckDuckGo (grátis, sem chave)"

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    def configured(self) -> bool:
        return True

    async def search(self, query: str, limit: int) -> list[SearchResult]:
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT_S, transport=self._transport,
                                         headers={"User-Agent": "Mozilla/5.0 (compatible; LeitorLocal)"}) as client:
                resp = await client.post(URL, data={"q": query, "kl": REGION})
        except httpx.HTTPError as exc:
            raise SearchError("Não foi possível falar com o DuckDuckGo. Confira a internet.") from exc
        if resp.status_code != 200:
            raise _blocked()
        results = parse(resp.text, limit)
        if not results and "no-results" not in resp.text:
            raise _blocked()
        return results


def _blocked() -> SearchError:
    return SearchError("O DuckDuckGo não respondeu à pesquisa agora (limite ou verificação). Tente mais tarde.")


def parse(html: str, limit: int) -> list[SearchResult]:
    from lxml import html as lxml_html

    if not html.strip():
        return []
    out: list[SearchResult] = []
    seen: set[str] = set()
    for block in lxml_html.fromstring(html).xpath('//div[contains(@class, "result__body")]/..'):
        if "result--ad" in block.get("class", ""):
            continue
        links = block.xpath('.//a[contains(@class, "result__a")]')
        if not links:
            continue
        url = _target(links[0].get("href", ""))
        if not url or url in seen:
            continue
        seen.add(url)
        snippet = block.xpath('.//*[contains(@class, "result__snippet")]')
        out.append(SearchResult(links[0].text_content().strip(), url,
                                snippet[0].text_content().strip() if snippet else ""))
        if len(out) >= limit:
            break
    return out


def _target(href: str) -> str:
    """Endereço final do resultado; alguns vêm embrulhados em um redirecionamento do próprio site."""
    parts = urlsplit(href)
    host = parts.hostname or ""
    if host == "duckduckgo.com" or host.endswith(".duckduckgo.com"):
        if parts.path != "/l/":
            return ""                       # anúncios e links internos
        href = parse_qs(parts.query).get("uddg", [""])[0]
    return href if href.startswith(("http://", "https://")) else ""
