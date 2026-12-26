"""The API as a process of its own, on a database of its own, and what to send it many times at
once. A `TestClient` runs every request on an event loop of its own, so nothing ever waits in it."""

import asyncio
import os
import re
import subprocess
import sys
import time
from collections import Counter
from collections.abc import Coroutine, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import URL

from server.config.settings import REPOSITORY_ROOT

# Longer than anything the server may take, so that a request without an answer is a failure.
PATIENCE_SECONDS = 20


@dataclass(frozen=True)
class Answer:
    # 0 when there was none.
    status: int
    head: str
    body: str
    seconds: float


@dataclass(frozen=True)
class LiveServer:
    port: int
    log: Path

    async def ask(
        self,
        method: str,
        path: str,
        token: str | None = None,
        body: str = "",
        address: str = "192.0.2.1",
        headers: Mapping[str, str] | None = None,
    ) -> Answer:
        asked = time.monotonic()
        try:
            async with asyncio.timeout(PATIENCE_SECONDS):
                reader, writer = await self.send(method, path, token, body, address, headers)
                head, _, content = (await reader.read()).decode().partition("\r\n\r\n")
                writer.close()
        except (OSError, TimeoutError):
            head = content = ""
        status = int(head.split()[1]) if head else 0
        return Answer(status, head.lower(), content, time.monotonic() - asked)

    async def send(
        self,
        method: str,
        path: str,
        token: str | None = None,
        body: str = "",
        address: str = "192.0.2.1",
        headers: Mapping[str, str] | None = None,
    ) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        """For a caller that does not wait for the answer."""
        lines = [
            f"{method} {path} HTTP/1.1",
            "Host: localhost",
            "Connection: close",
            f"X-Real-IP: {address}",
            "Content-Type: application/json",
            f"Content-Length: {len(body)}",
            *([] if token is None else [f"Authorization: Bearer {token}"]),
            *(f"{name}: {value}" for name, value in (headers or {}).items()),
        ]
        reader, writer = await asyncio.open_connection("127.0.0.1", self.port)
        writer.write(("\r\n".join(lines) + "\r\n\r\n" + body).encode())
        await writer.drain()
        return reader, writer


async def repeat_during(
    burst: list[Coroutine[object, object, Answer]], server: LiveServer, path: str, token: str | None
) -> tuple[list[Answer], list[Answer]]:
    """The answers of the burst, and those of a caller who asks for `path` over and over in it."""
    answering = asyncio.gather(*burst)
    meanwhile = []
    while not answering.done():
        meanwhile.append(await server.ask("GET", path, token))
        await asyncio.sleep(0.02)
    return await answering, meanwhile


def counted(answers: list[Answer]) -> Counter[int]:
    return Counter(answer.status for answer in answers)


def slowest(answers: list[Answer]) -> float:
    return max((answer.seconds for answer in answers), default=0)


@contextmanager
def running_server(database: URL, directory: Path) -> Iterator[LiveServer]:
    log = directory / "server.log"
    command = [sys.executable, "-m", "uvicorn", "server.api.app:create_app", "--factory"]
    # Port 0 takes a free one, which the log then names.
    options = ["--host", "127.0.0.1", "--port", "0", "--no-access-log", "--no-proxy-headers"]
    environment = os.environ | {
        "ENVIRONMENT": "local",
        # Requests then come from the address they name.
        "BEHIND_PROXY": "true",
        "DATABASE_URL": database.render_as_string(hide_password=False),
    }
    with log.open("w") as output:
        process = subprocess.Popen(
            command + options,
            cwd=REPOSITORY_ROOT,
            env=environment,
            stdout=output,
            stderr=subprocess.STDOUT,
        )
    try:
        yield LiveServer(announced_port(log), log)
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def announced_port(log: Path) -> int:
    for _ in range(300):
        if found := re.search(r"running on http://127\.0\.0\.1:(\d+)", log.read_text()):
            return int(found[1])
        time.sleep(0.1)
    raise AssertionError(f"the server did not start: {log.read_text()}")
