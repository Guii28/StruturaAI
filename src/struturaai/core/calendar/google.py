"""Google Agenda: OAuth 2.0 para aplicativo instalado (PKCE + retorno em 127.0.0.1) e a API REST v3.

O ID do cliente é criado pelo próprio usuário no Google Cloud e fica nas configurações. A chave secreta
do cliente e o token de acesso ficam só no Gerenciador de Credenciais do Windows, nunca no banco nem nos logs.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any, Protocol
from urllib.parse import parse_qs, quote, urlencode, urlparse

import httpx

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
API = "https://www.googleapis.com/calendar/v3"
SCOPES = ("https://www.googleapis.com/auth/calendar.events",
          "https://www.googleapis.com/auth/calendar.calendarlist.readonly")
KEYRING_SERVICE = "StruturaAI"
REFRESH_TOKEN = "google_refresh_token"
CLIENT_SECRET = "google_client_secret"


class GoogleError(Exception):
    def __init__(self, message: str, status: int = 0) -> None:
        super().__init__(message)
        self.status = status


class NotConnected(GoogleError):
    pass


class Credentials(Protocol):
    def get(self, name: str) -> str | None: ...
    def set(self, name: str, value: str) -> None: ...
    def delete(self, name: str) -> None: ...


class WindowsCredentials:
    """Gerenciador de Credenciais do Windows (pacote keyring)."""

    def get(self, name: str) -> str | None:
        import keyring

        try:
            return keyring.get_password(KEYRING_SERVICE, name)
        except keyring.errors.KeyringError:
            return None

    def set(self, name: str, value: str) -> None:
        import keyring

        try:
            keyring.set_password(KEYRING_SERVICE, name, value)
        except keyring.errors.KeyringError as exc:
            raise GoogleError("Não foi possível gravar no Gerenciador de Credenciais do Windows.") from exc

    def delete(self, name: str) -> None:
        import keyring

        try:
            keyring.delete_password(KEYRING_SERVICE, name)
        except keyring.errors.KeyringError:
            pass


def pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)[:96]
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return verifier, base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


def auth_url(client_id: str, redirect_uri: str, challenge: str, state: str) -> str:
    return AUTH_URL + "?" + urlencode({
        "client_id": client_id, "redirect_uri": redirect_uri, "response_type": "code", "scope": " ".join(SCOPES),
        "code_challenge": challenge, "code_challenge_method": "S256", "state": state,
        "access_type": "offline", "prompt": "consent"})


class Loopback:
    """Servidor temporário em 127.0.0.1 que recebe o retorno do navegador."""

    def __init__(self, state: str) -> None:
        self.state = state
        self.code: str | None = None
        self.error: str | None = None
        self.done = threading.Event()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                query = parse_qs(urlparse(self.path).query)
                if query.get("state", [""])[0] != outer.state:
                    self.send_response(404)
                    self.end_headers()
                    return
                outer.code = query.get("code", [None])[0]
                outer.error = query.get("error", [None])[0]
                text = ("Conexão concluída. Pode fechar esta aba e voltar ao StruturaAI." if outer.code
                        else "A autorização não foi concluída. Volte ao StruturaAI para tentar de novo.")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(f"<!doctype html><meta charset=utf-8><p>{text}</p>".encode())
                outer.done.set()

            def log_message(self, *args: Any) -> None:  # a URL tem o código: não vai para o log
                pass

        self._server = HTTPServer(("127.0.0.1", 0), Handler)
        self.redirect_uri = f"http://127.0.0.1:{self._server.server_port}"
        threading.Thread(target=self._server.serve_forever, name="oauth-loopback", daemon=True).start()

    def wait(self, timeout: float) -> str:
        try:
            if not self.done.wait(timeout):
                raise GoogleError("Tempo esgotado esperando a autorização no navegador.")
            if not self.code:
                raise GoogleError("Autorização recusada no Google.")
            return self.code
        finally:
            self.close()

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()


class GoogleClient:
    def __init__(self, credentials: Credentials, client_id: str,
                 transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.credentials = credentials
        self.client_id = client_id
        self._http = httpx.AsyncClient(timeout=30, transport=transport)
        self._access: str | None = None
        self._expires = 0.0

    async def aclose(self) -> None:
        await self._http.aclose()

    # ------------------------------------------------------------------ OAuth
    async def _token(self, data: dict[str, str]) -> dict[str, Any]:
        secret = self.credentials.get(CLIENT_SECRET)
        if secret:
            data["client_secret"] = secret
        data["client_id"] = self.client_id
        try:
            r = await self._http.post(TOKEN_URL, data=data)
        except httpx.HTTPError as exc:
            raise GoogleError("Sem conexão com o Google.") from exc
        if r.status_code != 200:
            code = ""
            try:
                code = r.json().get("error", "")
            except ValueError:
                pass
            if code == "invalid_grant":
                raise NotConnected("A conexão com o Google expirou. Conecte de novo nas configurações.", 401)
            if code == "invalid_client":
                raise GoogleError("O Google recusou o ID ou a chave secreta do cliente.", r.status_code)
            raise GoogleError(f"O Google recusou a autorização ({code or r.status_code}).", r.status_code)
        body = r.json()
        self._access = body["access_token"]
        self._expires = time.monotonic() + int(body.get("expires_in", 3600)) - 60
        return body

    async def exchange_code(self, code: str, verifier: str, redirect_uri: str) -> None:
        body = await self._token({"grant_type": "authorization_code", "code": code, "code_verifier": verifier,
                                  "redirect_uri": redirect_uri})
        if not body.get("refresh_token"):
            raise GoogleError("O Google não devolveu o token de acesso contínuo. Tente conectar de novo.")
        self.credentials.set(REFRESH_TOKEN, body["refresh_token"])

    async def _access_token(self) -> str:
        if self._access and time.monotonic() < self._expires:
            return self._access
        refresh = self.credentials.get(REFRESH_TOKEN)
        if not refresh or not self.client_id:
            raise NotConnected("O Google Agenda não está conectado.")
        await self._token({"grant_type": "refresh_token", "refresh_token": refresh})
        assert self._access
        return self._access

    async def disconnect(self) -> None:
        refresh = self.credentials.get(REFRESH_TOKEN)
        self.credentials.delete(REFRESH_TOKEN)
        self._access = None
        if refresh:
            try:
                await self._http.post(REVOKE_URL, data={"token": refresh})
            except httpx.HTTPError:
                pass

    # ------------------------------------------------------------------ API
    async def _request(self, method: str, path: str, *, params: dict | None = None, json: dict | None = None,
                       headers: dict | None = None) -> dict[str, Any]:
        for attempt in (1, 2):
            token = await self._access_token()
            try:
                r = await self._http.request(method, API + path, params=params, json=json,
                                             headers={**(headers or {}), "Authorization": f"Bearer {token}"})
            except httpx.HTTPError as exc:
                raise GoogleError("Sem conexão com o Google.") from exc
            if r.status_code == 401 and attempt == 1:
                self._access = None
                continue
            if r.status_code >= 400:
                raise GoogleError(f"O Google Agenda respondeu com erro {r.status_code}.", r.status_code)
            return r.json() if r.content else {}
        raise NotConnected("O Google recusou o acesso. Conecte de novo.", 401)

    async def calendar_list(self) -> list[dict[str, Any]]:
        out, page = [], None
        while True:
            body = await self._request("GET", "/users/me/calendarList",
                                       params={"pageToken": page} if page else None)
            out += body.get("items", [])
            page = body.get("nextPageToken")
            if not page:
                return out

    async def events(self, calendar_id: str, sync_token: str | None) -> tuple[list[dict[str, Any]], str | None]:
        """Eventos novos ou alterados desde `sync_token` (None = todos). Devolve também o próximo token."""
        out, page = [], None
        while True:
            params: dict[str, Any] = {"maxResults": 2500, "singleEvents": "false"}
            if sync_token:
                params["syncToken"] = sync_token
            if page:
                params["pageToken"] = page
            body = await self._request("GET", f"/calendars/{quote(calendar_id, safe='')}/events", params=params)
            out += body.get("items", [])
            page = body.get("nextPageToken")
            if not page:
                return out, body.get("nextSyncToken")

    def _event_path(self, calendar_id: str, event_id: str = "") -> str:
        base = f"/calendars/{quote(calendar_id, safe='')}/events"
        return f"{base}/{quote(event_id, safe='')}" if event_id else base

    async def get_event(self, calendar_id: str, event_id: str) -> dict[str, Any]:
        return await self._request("GET", self._event_path(calendar_id, event_id))

    async def insert_event(self, calendar_id: str, body: dict) -> dict[str, Any]:
        return await self._request("POST", self._event_path(calendar_id), json=body)

    async def patch_event(self, calendar_id: str, event_id: str, body: dict, etag: str | None) -> dict[str, Any]:
        return await self._request("PATCH", self._event_path(calendar_id, event_id), json=body,
                                   headers={"If-Match": etag} if etag else None)

    async def delete_event(self, calendar_id: str, event_id: str) -> None:
        await self._request("DELETE", self._event_path(calendar_id, event_id))
