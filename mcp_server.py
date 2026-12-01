#!/usr/bin/env python3
"""Remote MCP server exposing a read-only Perplexity credit check.

Runs on your Mac (127.0.0.1:8765, streamable HTTP at /mcp). Expose it to
Perplexity with a cloudflared tunnel; see deploy/README.md.

Security model
  * Bearer-token auth on every request (token lives in macOS Keychain or
    $PPLX_MCP_TOKEN). The server refuses to start without one.
  * Binds to loopback only; the tunnel is the only way in.
  * The only tool returns credit balances. The Perplexity session cookie is
    read locally by check_credits.py and is never returned or logged.
"""
from __future__ import annotations

import hmac
import os
import subprocess
import sys

from fastmcp import FastMCP

import check_credits

HOST = os.getenv("PPLX_MCP_HOST", "127.0.0.1")
PORT = int(os.getenv("PPLX_MCP_PORT", "8765"))
KEYCHAIN_SERVICE = "pplx-mcp-token"

mcp = FastMCP("pplx-billing")


@mcp.tool
def get_credits() -> dict:
    """Read the Perplexity Computer credit balance (recurring, purchased, bonus, total) and renewal date. Read-only."""
    try:
        return check_credits.get_credits()
    except check_credits.NotLoggedIn as e:
        return {"error": "not_logged_in", "detail": str(e)}
    except Exception as e:  # network/shape errors; never include headers or cookies
        return {"error": "failed", "detail": type(e).__name__}


def load_token() -> str:
    tok = os.getenv("PPLX_MCP_TOKEN")
    if not tok:
        try:
            tok = subprocess.run(
                ["security", "find-generic-password", "-a", "pplx", "-s", KEYCHAIN_SERVICE, "-w"],
                capture_output=True, text=True, check=True,
            ).stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            tok = ""
    if len(tok) < 24:
        sys.exit("Missing/short auth token. Create one:\n"
                 f"  security add-generic-password -a pplx -s {KEYCHAIN_SERVICE} -U -w \"$(openssl rand -hex 32)\"")
    return tok


class BearerAuth:
    """Pure-ASGI middleware (safe for streaming responses)."""

    def __init__(self, app, token: str):
        self.app, self.token = app, token.encode()

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            headers = dict(scope["headers"])
            supplied = headers.get(b"authorization", b"")
            ok = supplied.lower().startswith(b"bearer ") and hmac.compare_digest(supplied[7:].strip(), self.token)
            if not ok:
                await send({"type": "http.response.start", "status": 401,
                            "headers": [(b"content-type", b"text/plain"), (b"www-authenticate", b"Bearer")]})
                await send({"type": "http.response.body", "body": b"unauthorized"})
                return
        await self.app(scope, receive, send)


def build_app():
    return BearerAuth(mcp.http_app(path="/mcp"), load_token())


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(build_app(), host=HOST, port=PORT, log_level="warning")
