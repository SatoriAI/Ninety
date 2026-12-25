"""What an assistant asks for, from the authorization request to the user's decision."""

import logging
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta
from urllib.parse import urlencode

from pydantic import SecretStr
from sqlalchemy import ColumnElement, delete, select, update
from sqlalchemy.orm import Session

from server.domain.accounts.assistant_addresses import (
    NotStorable,
    carries_an_answer,
    host_of,
    read_address,
)
from server.domain.accounts.locking import lock_account
from server.domain.accounts.models import AccountSession, AssistantRequest
from server.domain.accounts.secret_values import digest, new_secret

# As warnings, because that is where the log of the API begins.
logger = logging.getLogger(__name__)

# The user may have to sign in with Hevy before the consent screen.
REQUEST_LIFETIME = timedelta(minutes=10)
# The assistant exchanges the code as soon as the browser arrives with it.
CODE_LIFETIME = timedelta(seconds=60)
# What the contract bounds in `AssistantRequest`, and what it need not show but has to return.
MOST_NAME, MOST_STATE = 60, 512
S256_DIGEST = re.compile(r"[A-Za-z0-9_-]{43}")
# What OAuth lets a `state` be: visible ASCII and the space. Anything else is not text to store.
STATE = re.compile(rf"[ -~]{{0,{MOST_STATE}}}")
# What a request can be granted, in the order it is stored in. `ninety:write` is not among them.
GRANTED = ("ninety:read", "ninety:propose")


@dataclass(frozen=True)
class Asked:
    """An authorization request that was checked: the client, its redirect address and the rest
    are what the authorization endpoint found valid."""

    client_id: str
    client_name: str
    redirect_uri: str
    state: str | None
    code_challenge: str
    scopes: tuple[str, ...]
    resource: str


@dataclass(frozen=True)
class Decided:
    redirect_uri: str
    state: str | None
    # None when the user refused.
    code: SecretStr | None


def store_request(session: Session, asked: Asked, now: datetime, *, resource: str) -> SecretStr:
    """Return the handle the browser carries to the consent screen.

    The one gate for what is stored. It refuses with `NotStorable`, and never cuts or rewrites,
    whatever the lookup could not return as it is or the answer could not be sent to as it is.
    `resource` is the one resource there is; a request for another is refused. From here on the
    row is not changed except by the decision, so what was shown is what an approval grants.

    One thing is made uniform: the scopes are stored without repeats, in one order, with the
    narrower one a broader includes, so that the list names every scope it grants."""
    name = asked.client_name
    shown_whole = name == name.strip() and all(map(fits_one_line, name))
    if not 0 < len(name) <= MOST_NAME or not shown_whole:
        raise NotStorable("client_name")
    read_address(asked.client_id, "client_id")
    redirect = read_address(asked.redirect_uri, "redirect_uri", loopback_http=True)
    if carries_an_answer(redirect.query):
        raise NotStorable("redirect_uri")
    if asked.state is not None and STATE.fullmatch(asked.state) is None:
        raise NotStorable("state")
    if S256_DIGEST.fullmatch(asked.code_challenge) is None:
        raise NotStorable("code_challenge")
    if asked.resource != resource:
        raise NotStorable("resource")
    wanted = set(asked.scopes)
    if not wanted or not wanted <= set(GRANTED):
        raise NotStorable("scopes")
    includes = wanted | ({"ninety:read"} if "ninety:propose" in wanted else set())
    handle = new_secret()
    session.add(
        AssistantRequest(
            handle_digest=digest(handle),
            client_id=asked.client_id,
            client_name=name,
            redirect_uri=asked.redirect_uri,
            state=asked.state,
            code_challenge=asked.code_challenge,
            scopes=[scope for scope in GRANTED if scope in includes],
            resource=resource,
            expires_at=now + REQUEST_LIFETIME,
        )
    )
    # So that whatever a constraint still refuses is raised here and not at the caller's commit.
    session.flush()
    return SecretStr(handle)


def fits_one_line(character: str) -> bool:
    """Not a control or format character, which cover the ones that turn the direction of text,
    not a separator that breaks a line, and not a code point that is nobody's letter."""
    return unicodedata.category(character) not in {"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"}


def look_up_request(session: Session, handle: str, now: datetime) -> AssistantRequest | None:
    return session.scalar(select(AssistantRequest).where(*waiting(handle, now)))


def decide_request(
    session: Session, deciding: AccountSession, handle: str, approve: bool, now: datetime
) -> Decided | None:
    """None when the handle is unknown, expired or was decided before, and when the session that
    decides has ended. Raises `AccountGone` for an account that was removed.

    The account's lock first, which `end_all_sessions` takes too: whichever of a decision and a
    sign-out everywhere comes second sees what the first did. A caller must not lock the row of
    `deciding` before this: a sign-out that holds the account would wait for that row, and this
    for the account. Then one statement either way, so that of two decisions with the same
    handle only one finds it."""
    account_id, session_id = deciding.account_id, deciding.id
    lock_account(session, account_id)
    # Asked again under the lock: the row in hand was read before it, and can be gone by now.
    still_there = select(AccountSession.id).where(AccountSession.id == session_id)
    if session.scalar(still_there) is None:
        return None
    found = waiting(handle, now)
    shown = (AssistantRequest.client_id, AssistantRequest.redirect_uri, AssistantRequest.state)
    code = SecretStr(new_secret()) if approve else None
    if code is None:
        decided = session.execute(delete(AssistantRequest).where(*found).returning(*shown))
    else:
        approved = {
            "handle_digest": None,
            "account_id": account_id,
            "code_digest": digest(code.get_secret_value()),
            "expires_at": now + CODE_LIFETIME,
        }
        decided = session.execute(
            update(AssistantRequest).where(*found).values(approved).returning(*shown)
        )
    row = decided.one_or_none()
    if row is None:
        return None
    client_id, redirect_uri, state = row
    outcome = "approved" if approve else "refused"
    logger.warning("Account %s %s an assistant of %s", account_id, outcome, host_of(client_id))
    return Decided(redirect_uri, state, code)


def waiting(handle: str, now: datetime) -> tuple[ColumnElement[bool], ColumnElement[bool]]:
    return AssistantRequest.handle_digest == digest(handle), AssistantRequest.expires_at > now


def redirect_address(decided: Decided, issuer: str) -> str:
    """Where the browser goes with the answer: the stored address as it is, character for
    character, and then the answer. Nothing of the address is read or encoded again, so the
    address begins with what the consent screen showed. `iss` goes with a refusal too, so that a
    client can tell whose answer it is."""
    code = decided.code
    answer = {"error": "access_denied"} if code is None else {"code": code.get_secret_value()}
    return with_answer(decided.redirect_uri, answer, decided.state, issuer)


def with_answer(redirect_uri: str, answer: dict[str, str], state: str | None, issuer: str) -> str:
    """Every answer sent to a client is built here, so that none goes without `iss`."""
    if state is not None:
        answer = answer | {"state": state}
    joint = "&" if "?" in redirect_uri else "?"
    return f"{redirect_uri}{joint}{urlencode(answer | {'iss': issuer})}"
