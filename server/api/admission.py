"""Who may use the database now, and who waits. `docs/ARCHITECTURE.md` says why ("Requests at
once")."""

import asyncio
from collections.abc import AsyncIterator, Callable, Hashable
from contextlib import AsyncExitStack, asynccontextmanager
from weakref import WeakValueDictionary

from anyio.lowlevel import RunVar
from fastapi import Request
from fastapi.security.utils import get_authorization_scheme_param

from server.api.client_address import client_address
from server.api.errors import CodedError
from server.config.settings import Settings
from server.domain.accounts.secret_values import digest

# How many requests of each kind are inside at once. Each uses at most one worker thread and one
# pooled connection at a time. Together they must stay well below the 40 worker threads.
TRANSACTIONS = 15
HEVY_CALLS = 10
WEBHOOKS = 5
# The size of the pool, so that nobody inside waits for a connection.
CONNECTIONS = TRANSACTIONS + HEVY_CALLS + WEBHOOKS
# Of the first two kinds, for one account. A third, so that three have to try to fill them.
MOST_OF_ONE_ACCOUNT = 5
# Of those, for the account's assistants together: one that repeats itself leaves the app the rest.
MOST_OF_ASSISTANTS = 2
# Hevy gives up on a webhook after 5 seconds, and a person about as soon.
MAX_WAIT_SECONDS = 4
# Tokens whose account is remembered. Some 2 MB, and forgetting one costs nothing.
MAX_REMEMBERED = 10_000


class Share:
    """The most places one client can hold at once."""

    def __init__(self, most_of_one: int) -> None:
        self._most_of_one = most_of_one
        # An entry lives as long as somebody holds or waits for one of its places.
        self._clients: WeakValueDictionary[Hashable, asyncio.Semaphore] = WeakValueDictionary()

    def of(self, client: Hashable) -> asyncio.Semaphore:
        return self._clients.setdefault(client, asyncio.Semaphore(self._most_of_one))


class Lane:
    """A number of places, of which one client can hold a part. Whoever waits holds no thread and
    no connection, first for a place of its own client and then, behind a few of each other client,
    for one of all."""

    def __init__(self, places: int, most_of_one: int) -> None:
        self._places = asyncio.Semaphore(places)
        self._share = Share(most_of_one)

    @asynccontextmanager
    async def place(
        self, request: Request, client: Callable[[], Hashable], smaller: Share | None = None
    ) -> AsyncIterator[None]:
        """`smaller` bounds a part of what the client holds here. It comes first, so that whoever
        waits for it keeps no place of the client from its other requests."""
        shares = [self._share] if smaller is None else [smaller, self._share]
        async with AsyncExitStack() as held:
            async with bounded_wait(request):
                while True:
                    counted_as = client()
                    async with AsyncExitStack() as own:
                        for share in shares:
                            await own.enter_async_context(share.of(counted_as))
                        if client() == counted_as:
                            held.push_async_exit(own.pop_all())
                            break
                    # Somebody found out whose token it is while this one waited: into that line.
                await held.enter_async_context(self._places)
            yield


@asynccontextmanager
async def bounded_wait(request: Request) -> AsyncIterator[None]:
    """End the wait inside when it has been too long or the client has gone."""
    try:
        async with asyncio.timeout(MAX_WAIT_SECONDS) as limit:
            # Nothing cancels a request whose client hangs up. This starts only if there is a wait.
            watching = asyncio.create_task(end_when_left(request, limit))
            try:
                yield
            finally:
                watching.cancel()
    except TimeoutError:
        # The one code of the contract for this, also when others are what fills the places. A
        # client that has gone does not receive it.
        raise CodedError(
            429,
            "Too many requests at once. Try again in a moment.",
            "rate_limited",
            headers={"Retry-After": "1"},
        ) from None


async def end_when_left(request: Request, limit: asyncio.Timeout) -> None:
    # The body has been read by now, or the route does not want one: a dependency that reads it by
    # itself, like the webhook's, comes before the one that is admitted. A route can refuse to read
    # a body this long; the error ends this task alone, and the wait goes on unwatched.
    while (await request.receive())["type"] != "http.disconnect":
        pass
    limit.reschedule(0)


class KnownAccounts:
    """Whose token it is, once a request has shown it: finding that out takes the database."""

    def __init__(self) -> None:
        self._accounts: dict[bytes, int] = {}

    def get(self, token: bytes) -> int | None:
        return self._accounts.get(token)

    def remember(self, token: bytes, account_id: int) -> None:
        self._accounts[token] = account_id
        if len(self._accounts) > MAX_REMEMBERED:
            del self._accounts[next(iter(self._accounts))]

    def forget(self, token: bytes) -> None:
        self._accounts.pop(token, None)


class Admission:
    def __init__(self) -> None:
        self.transactions = Lane(TRANSACTIONS, MOST_OF_ONE_ACCOUNT)
        self.hevy_calls = Lane(HEVY_CALLS, MOST_OF_ONE_ACCOUNT)
        # They come from one client, Hevy.
        self.webhooks = Lane(WEBHOOKS, WEBHOOKS)
        self.assistants = Share(MOST_OF_ASSISTANTS)
        self._known = KnownAccounts()

    @asynccontextmanager
    async def admit(
        self, lane: Lane, request: Request, smaller: Share | None = None
    ) -> AsyncIterator[None]:
        """Whoever looks for the session of the request leaves its account, or None, in
        `request.state.account_id`."""
        token = token_digest(request)
        settings: Settings = request.app.state.settings
        address = client_address(request, settings.behind_proxy)

        def client() -> int | str | None:
            # All requests without a token count as one client. A token that nobody has shown to be
            # an account's counts by its address, or everyone who makes up tokens would be many.
            return None if token is None else self._known.get(token) or address

        try:
            async with lane.place(request, client, smaller):
                yield
        finally:
            if token is not None and hasattr(request.state, "account_id"):
                if request.state.account_id is None:
                    # Made up, or ended: whoever still sends it does not use up the account's share.
                    self._known.forget(token)
                else:
                    self._known.remember(token, request.state.account_id)


def token_digest(request: Request) -> bytes | None:
    """Read like `HTTPBearer` reads it. That one would put a session in the contract of every
    operation that is admitted."""
    _, token = get_authorization_scheme_param(request.headers.get("authorization"))
    return digest(token) if token else None


_admission: RunVar[Admission] = RunVar("admission")


def current_admission() -> Admission:
    """One per event loop, which its semaphores belong to. The server has one; with a `TestClient`
    each request has its own."""
    admission = _admission.get(None)
    if admission is None:
        admission = Admission()
        _admission.set(admission)
    return admission
