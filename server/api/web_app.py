from pathlib import Path

from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

from server.api.response_headers import page_headers

# First path segments that belong to machines: an unknown path below one is an error, not a page.
API_ROOTS = ("api", "mcp", "webhooks", "oauth", ".well-known")
# Where Expo writes files with a content hash in their name.
HASHED_DIRECTORIES = ("_expo/static/", "assets/")


class WebApp(StaticFiles):
    """The exported web app. The router calls it for a request that no route matched."""

    def __init__(self, directory: Path) -> None:
        super().__init__(directory=directory)
        self._headers = page_headers(directory / "index.html")

    async def get_response(self, path: str, scope: Scope) -> Response:
        if scope["method"] not in ("GET", "HEAD") or path.split("/")[0] in API_ROOTS:
            raise HTTPException(404)
        try:
            response = await super().get_response(path, scope)
            hashed = path.startswith(HASHED_DIRECTORIES)
        except HTTPException:
            # Not a file, so it is an address inside the app, which the app itself resolves.
            response = await super().get_response("index.html", scope)
            hashed = False
        # `no-cache` still lets a browser keep the file, but it has to ask before using it.
        response.headers["cache-control"] = (
            "public, max-age=31536000, immutable" if hashed else "no-cache"
        )
        response.headers.update(self._headers)
        return response
