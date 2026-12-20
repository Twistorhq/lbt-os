"""Open CORS for the public intake path only.

A shop's website form posts from the shop's own domain, which is not in
the app's CORS allowlist. This ASGI middleware answers the preflight
and adds a wildcard origin, without credentials, for exactly
POST /api/v1/intake/leads. Every other path keeps the app's CORS rules.

Prepared by Twistor Holdings LLC
"""

from __future__ import annotations

INTAKE_PATH = "/api/v1/intake/leads"
_HEADERS = [
    (b"access-control-allow-origin", b"*"),
    (b"access-control-allow-methods", b"POST, OPTIONS"),
    (b"access-control-allow-headers", b"content-type, x-twistor-intake-key"),
    (b"access-control-max-age", b"600"),
]


class IntakeCORSMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http" or scope.get("path") != INTAKE_PATH:
            await self.app(scope, receive, send)
            return
        if scope.get("method") == "OPTIONS":
            await send(
                {"type": "http.response.start", "status": 204, "headers": _HEADERS}
            )
            await send({"type": "http.response.body", "body": b""})
            return

        async def send_with_cors(message):
            if message["type"] == "http.response.start":
                kept = [
                    (k, v)
                    for k, v in message.get("headers", [])
                    if not k.lower().startswith(b"access-control-")
                ]
                message = {**message, "headers": kept + _HEADERS}
            await send(message)

        await self.app(scope, receive, send_with_cors)
