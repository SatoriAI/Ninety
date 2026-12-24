"""How a request reaches Hevy: over HTTPS, under one deadline, and with nothing quoted in errors."""

import http.client
import re
import socket
import threading
import time
from collections.abc import Callable, Mapping
from contextlib import suppress
from datetime import timedelta
from typing import Literal

from pydantic import ValidationError

from server.hevy.errors import HevyError, HevyUnavailable

# Of the connection, and of each read after it.
TIMEOUT_SECONDS = 10
# Of the whole request: a server that sends a byte now and then never runs into the one above.
DEADLINE_SECONDS = 20
# Hevy counts in fixed windows of this length and sends no `Retry-After`.
RATE_LIMIT_WINDOW = timedelta(minutes=5)
# All that a request other than a GET can go to. A workout is not among them and never will be.
CHANGEABLE = (
    ("POST", "hevy.com", re.compile("/api/token")),
    ("POST", "api.hevyapp.com", re.compile("/v1/(routine_folders|routines)")),
    ("PUT", "api.hevyapp.com", re.compile("/v1/routines/[A-Za-z0-9_-]{1,64}")),
)


def connect(host: str) -> http.client.HTTPConnection:
    # Not `urllib`: it would follow a redirect, and every request carries a token or a secret.
    return http.client.HTTPSConnection(host, timeout=TIMEOUT_SECONDS)


def send(
    method: Literal["GET", "POST", "PUT"],
    host: str,
    path: str,
    headers: Mapping[str, str],
    *,
    body: str | None = None,
    max_answer_bytes: int,
) -> tuple[int, bytes]:
    if method != "GET" and not may_change(method, host, path):
        raise ValueError("Ninety never changes this in Hevy")
    headers = {"Accept": "application/json", "User-Agent": "Ninety", **headers}
    started = time.monotonic()
    late = threading.Event()
    timer = None
    failure = None
    sendable = True
    connection = connect(host)
    try:
        connection.connect()
        # Taken now: `http.client` lets go of the socket before the body is read.
        timer = threading.Timer(
            max(0, started + DEADLINE_SECONDS - time.monotonic()), hang_up, (connection.sock, late)
        )
        timer.start()
        connection.request(method, path, body, headers)
        response = connection.getresponse()
        status, answer = response.status, response.read(max_answer_bytes)
        # `read` with a limit does not say so when Hevy hung up early.
        if response.length and len(answer) < max_answer_bytes:
            failure = "IncompleteRead"
    except (OSError, http.client.HTTPException) as error:
        failure = type(error).__name__
    except ValueError:
        # What a token that cannot be a header raises, and it quotes the token.
        sendable = False
    finally:
        if timer is not None:
            timer.cancel()
        connection.close()
    # First, because an answer cut off at the deadline can look like a complete one.
    if late.is_set():
        raise HevyUnavailable("No answer from Hevy before the deadline")
    if not sendable:
        raise HevyError("The request to Hevy holds something that cannot be sent")
    if failure is not None:
        raise HevyUnavailable(f"No answer from Hevy: {failure}")
    return status, answer


def may_change(method: str, host: str, path: str) -> bool:
    return any(
        (method, host) == (verb, its_host) and its_path.fullmatch(path) is not None
        for verb, its_host, its_path in CHANGEABLE
    )


def hang_up(connected: socket.socket, late: threading.Event) -> None:
    late.set()
    # The other thread is waiting in a read, which this ends. Hevy can have hung up already.
    with suppress(OSError):
        connected.shutdown(socket.SHUT_RDWR)


def read_answer[Answer](
    parse: Callable[[bytes], Answer], endpoint: str, status: int, body: bytes
) -> Answer:
    # Only the status goes into an error: the body is Hevy's text and can quote the request. For the
    # same reason an error is raised here outside `except`, which would keep the original in it.
    if status == 429:
        raise HevyUnavailable(f"The {endpoint} endpoint answered 429", wait=RATE_LIMIT_WINDOW)
    if status >= 500:
        raise HevyUnavailable(f"The {endpoint} endpoint answered {status}")
    if status != 200:
        raise HevyError(f"The {endpoint} endpoint answered {status}")
    try:
        return parse(body)
    except ValidationError as error:
        # Where the problem is, in the names of our own fields. Never what was there.
        places = {".".join(map(str, problem["loc"])) for problem in error.errors()}
    except (ValueError, ArithmeticError, RecursionError):
        places = {"not JSON"}
    raise HevyError(
        f"The {endpoint} endpoint answered 200 with something unusable: {sorted(places)[:3]}"
    )
