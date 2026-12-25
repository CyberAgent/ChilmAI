"""ローカル Web UI と API のリクエスト検証。"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from fastapi import HTTPException, Request
from starlette.datastructures import Headers
from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Receive, Scope, Send


class LocalHostMiddleware:
    def __init__(self, app: ASGIApp, configured_host: str = "") -> None:
        self.app = app
        self.allowed_hosts = {"localhost", "127.0.0.1", "[::1]"}
        host = configured_host.lower()
        # 全インターフェースへのバインドは任意の Host の許可を意味しない。
        if host and host not in {"0.0.0.0", "::", "[::]", "*"}:
            if ":" in host and not host.startswith("["):
                host = f"[{host}]"
            self.allowed_hosts.add(host)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in {"http", "websocket"}:
            hosts = Headers(scope=scope).getlist("host")
            # IPv6 リテラルの角括弧を保ち、末尾のポートだけを除く。
            if len(hosts) != 1 or re.sub(r":[0-9]+$", "", hosts[0].lower()) not in self.allowed_hosts:
                if scope["type"] == "websocket":
                    await send({"type": "websocket.close"})
                else:
                    await PlainTextResponse("Invalid host header", status_code=400)(scope, receive, send)
                return
        await self.app(scope, receive, send)


def _origin(url: str) -> tuple[str, str, int]:
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username is not None:
        raise ValueError("Invalid HTTP origin")
    port = parsed.port
    if port is None:
        port = 443 if parsed.scheme == "https" else 80
    return parsed.scheme, parsed.hostname, port


def check_same_origin(request: Request, *, allow_missing: bool = False) -> None:
    sources = request.headers.getlist("origin") or request.headers.getlist("referer")
    if not sources and allow_missing:
        return
    if len(sources) != 1:
        raise HTTPException(status_code=403, detail="Forbidden")
    try:
        source = _origin(sources[0])
        target = _origin(str(request.url))
    except ValueError as exc:
        raise HTTPException(status_code=403, detail="Forbidden") from exc
    if source != target:
        raise HTTPException(status_code=403, detail="Forbidden")
