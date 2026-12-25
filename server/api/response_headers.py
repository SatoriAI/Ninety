"""The headers that limit what a mistake or an injected script can do. `docs/ARCHITECTURE.md` says
why each is there ("Response headers")."""

import re
from base64 import b64encode
from collections.abc import Collection
from hashlib import sha256
from pathlib import Path

from fastapi import FastAPI
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from server.config.settings import Settings

ONE_YEAR = 365 * 24 * 60 * 60
# An answer that is not a page loads nothing, wherever somebody manages to open it.
ANSWER_HEADERS = {
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Cross-Origin-Resource-Policy": "same-origin",
}
# What a page could ask for and this one never does. Only names that browsers know: Chromium
# writes a warning to the console for any other.
UNUSED_FEATURES = (
    "accelerometer",
    "camera",
    "display-capture",
    "geolocation",
    "gyroscope",
    "hid",
    "magnetometer",
    "microphone",
    "midi",
    "payment",
    "publickey-credentials-get",
    "screen-wake-lock",
    "serial",
    "usb",
    "xr-spatial-tracking",
)
INLINE_STYLE = re.compile(r"<style\b[^>]*>(.*?)</style>", re.DOTALL | re.IGNORECASE)


def source_hash(text: str) -> str:
    return f"'sha256-{b64encode(sha256(text.encode()).digest()).decode()}'"


def page_headers(page: Path) -> dict[str, str]:
    """For the exported app. The hashes of its inline styles are read from its page, so they follow
    the build. An inline script is not looked for: the build has none and must not get one."""
    # A browser hashes the text after it has normalised the ends of lines, as reading does.
    styles = INLINE_STYLE.findall(page.read_text("utf-8"))
    policy = {
        "default-src": ["'none'"],
        "script-src": ["'self'"],
        # React Native Web adds an empty element and fills it rule by rule, through its sheet.
        "style-src": [source_hash(style) for style in (*styles, "")],
        "connect-src": ["'self'"],
        "base-uri": ["'none'"],
        "form-action": ["'none'"],
        "frame-ancestors": ["'none'"],
    }
    return {
        "Content-Security-Policy": "; ".join(
            f"{directive} {' '.join(sources)}" for directive, sources in policy.items()
        ),
        "Cross-Origin-Opener-Policy": "same-origin",
        "Permissions-Policy": ", ".join(f"{feature}=()" for feature in UNUSED_FEATURES),
        # The browser returns from signing in to a page here, with a code in its address.
        "Referrer-Policy": "no-referrer",
        "X-Frame-Options": "DENY",
    }


class ResponseHeaders:
    """Around the whole application, the answer to an error of ours included."""

    def __init__(
        self, app: ASGIApp, *, transport_security: bool, without_policy: Collection[str]
    ) -> None:
        self._app = app
        self._without_policy = without_policy
        self._everywhere = {"X-Content-Type-Options": "nosniff"}
        if transport_security:
            self._everywhere["Strict-Transport-Security"] = f"max-age={ONE_YEAR}"

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers.update(self._everywhere)
                # The web app has brought its own.
                own = "Content-Security-Policy" in headers
                if not own and scope["path"] not in self._without_policy:
                    headers.update(ANSWER_HEADERS)
            await send(message)

        await self._app(scope, receive, send_with_headers)


class GuardedApi(FastAPI):
    """Added with `add_middleware`, the headers would miss the answer to an unhandled exception,
    which is made outside every added middleware."""

    def build_middleware_stack(self) -> ASGIApp:
        settings: Settings = self.state.settings
        # They load scripts of others, and exist in a local run only.
        documentation = {self.docs_url, self.redoc_url} if self.openapi_url else set()
        return ResponseHeaders(
            super().build_middleware_stack(),
            # Outside a local run `Settings` takes only a `PUBLIC_URL` with https.
            transport_security=settings.environment != "local",
            without_policy=[path for path in documentation if path is not None],
        )
