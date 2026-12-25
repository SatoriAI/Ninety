"""What an assistant publishes about itself at the address that is its client ID.

Fetched on the event loop, so whoever waits for it holds no thread and no database connection.
Nothing the document names is fetched: no logo, no page, no key."""

import asyncio
import http.client
import io
import json
import ssl
import time
from dataclasses import dataclass
from typing import Any, cast

TIMEOUT_SECONDS = 3
MOST_DOCUMENT_BYTES = 16 * 1024
# The answer's head comes with it, and a host behind a proxy sends some kilobytes of it.
MOST_ANSWER_BYTES = 2 * MOST_DOCUMENT_BYTES
KEPT_SECONDS = 5 * 60
# One per client. A stranger who makes up client IDs fills this, and no more.
MOST_KEPT = 100


class Unusable(Exception):
    """The document is not one to go by. It says why in words of ours, never in the document's."""


@dataclass(frozen=True)
class ClientDocument:
    client_name: str
    redirect_uris: tuple[str, ...]


async def open_stream(host: str, port: int) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
    # The default context checks the certificate and that it is the host's.
    return await asyncio.open_connection(host, port, ssl=ssl.create_default_context())


class Received:
    """Bytes that have arrived, for `http.client` to read an answer from."""

    def __init__(self, answer: bytes) -> None:
        self._answer = answer

    def makefile(self, *_: object) -> io.BytesIO:
        return io.BytesIO(self._answer)


async def fetch(client_id: str, host: str) -> bytes:
    """The body of a 200 answer. A redirect is not followed: it is another status, and refused."""
    # The gate's parser has read the address: `https`, the host, perhaps a port, and the rest.
    rest = client_id.removeprefix("https://")
    authority = rest.split("/")[0].split("?")[0]
    target = rest.removeprefix(authority)
    port = int(authority.removeprefix(host).removeprefix(":") or 443)
    # The gate let through visible ASCII only, so nothing here can end a line.
    request = (
        f"GET {target if target.startswith('/') else '/' + target} HTTP/1.1\r\n"
        f"Host: {authority}\r\nAccept: application/json\r\nUser-Agent: Ninety\r\n"
        "Connection: close\r\n\r\n"
    )
    answer = bytearray()
    try:
        async with asyncio.timeout(TIMEOUT_SECONDS):
            reader, writer = await open_stream(host, port)
            try:
                writer.write(request.encode("ascii"))
                await writer.drain()
                # To the end, which the host makes after one answer, or to one byte too many:
                # asked for no more bytes, the stream gives none, as at the end.
                while arrived := await reader.read(MOST_ANSWER_BYTES + 1 - len(answer)):
                    answer += arrived
            finally:
                writer.close()
    except TimeoutError:
        raise Unusable("no answer in time") from None
    except OSError as error:
        raise Unusable(f"not reached: {type(error).__name__}") from None
    response = http.client.HTTPResponse(cast(Any, Received(bytes(answer))))
    try:
        response.begin()
        body = response.read(MOST_DOCUMENT_BYTES + 1)
    except http.client.HTTPException:
        raise Unusable("not an HTTP answer") from None
    if response.status != 200:
        raise Unusable(f"status {response.status}")
    if len(body) > MOST_DOCUMENT_BYTES:
        raise Unusable("too large")
    return body


def read_document(client_id: str, body: bytes) -> ClientDocument:
    try:
        document = json.loads(body)
    except (ValueError, RecursionError):
        raise Unusable("not JSON") from None
    # As strings, character for character: a document that names another client is that client's.
    if not isinstance(document, dict) or document.get("client_id") != client_id:
        raise Unusable("not about this client ID")
    name, addresses = document.get("client_name"), document.get("redirect_uris")
    if not isinstance(name, str) or not isinstance(addresses, list):
        raise Unusable("no name or no redirect addresses")
    return ClientDocument(name, tuple(each for each in addresses if isinstance(each, str)))


class ClientDocuments:
    """The documents that were usable, each for five minutes: an assistant that many people
    connect is asked once in that time. A refusal is not kept, so a repaired document works at
    once. Used on the event loop only, which is why nothing here is locked."""

    def __init__(self) -> None:
        self._kept: dict[str, tuple[float, ClientDocument]] = {}

    async def of(self, client_id: str, host: str) -> ClientDocument:
        kept = self._kept.get(client_id)
        if kept is not None and time.monotonic() < kept[0]:
            return kept[1]
        document = read_document(client_id, await fetch(client_id, host))
        self._kept[client_id] = (time.monotonic() + KEPT_SECONDS, document)
        if len(self._kept) > MOST_KEPT:
            del self._kept[next(iter(self._kept))]
        return document
