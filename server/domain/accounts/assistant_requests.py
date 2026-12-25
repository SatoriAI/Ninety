"""What an assistant asks for, from the authorization request to the user's decision."""

import logging
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta
from ipaddress import ip_address
from urllib.parse import parse_qsl, urlencode, urlsplit

from pydantic import SecretStr
from sqlalchemy import ColumnElement, delete, select, update
from sqlalchemy.orm import Session

from server.domain.accounts.models import AssistantRequest
from server.domain.accounts.secret_values import digest, new_secret

# As warnings, because that is where the log of the API begins.
logger = logging.getLogger(__name__)

# The user may have to sign in with Hevy before the consent screen.
REQUEST_LIFETIME = timedelta(minutes=10)
# The assistant exchanges the code as soon as the browser arrives with it.
CODE_LIFETIME = timedelta(seconds=60)
# What the contract bounds in `AssistantRequest`.
MOST_NAME, MOST_REDIRECT_URI, MOST_HOST = 60, 512, 253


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


class NotShowable(ValueError):
    """What was asked cannot be put before a person as the contract promises it."""


def store_request(session: Session, asked: Asked, now: datetime) -> SecretStr:
    """Return the handle the browser carries to the consent screen.

    The one gate for what a consent screen shows: it refuses, and never cuts or rewrites, a name
    or an address that the lookup could not return as it is. From here on the row is not changed
    except by the decision, so what was shown is what an approval grants."""
    name = asked.client_name
    if not 0 < len(name) <= MOST_NAME or any(not_for_one_line(character) for character in name):
        raise NotShowable("client_name")
    if len(asked.redirect_uri) > MOST_REDIRECT_URI:
        raise NotShowable("redirect_uri")
    for field in ("client_id", "redirect_uri"):
        if not in_one_form(urlsplit(getattr(asked, field)).netloc):
            raise NotShowable(field)
    # A broader scope includes the narrower, and the stored list names every scope it grants.
    includes_read = "ninety:propose" in asked.scopes and "ninety:read" not in asked.scopes
    scopes = [*(["ninety:read"] if includes_read else []), *asked.scopes]
    handle = new_secret()
    session.add(
        AssistantRequest(
            handle_digest=digest(handle),
            client_id=asked.client_id,
            client_name=asked.client_name,
            redirect_uri=asked.redirect_uri,
            state=asked.state,
            code_challenge=asked.code_challenge,
            scopes=scopes,
            resource=asked.resource,
            expires_at=now + REQUEST_LIFETIME,
        )
    )
    return SecretStr(handle)


def look_up_request(session: Session, handle: str, now: datetime) -> AssistantRequest | None:
    return session.scalar(select(AssistantRequest).where(*waiting(handle, now)))


def decide_request(
    session: Session, account_id: int, handle: str, approve: bool, now: datetime
) -> Decided | None:
    """None when the handle is unknown, expired or was decided before. One statement either way,
    so that of two decisions with the same handle only one finds it."""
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
    """Where the browser goes with the answer. `iss` goes with a refusal too, so that a client
    can tell whose answer it is."""
    code = decided.code
    answer = {"error": "access_denied"} if code is None else {"code": code.get_secret_value()}
    if decided.state is not None:
        answer["state"] = decided.state
    address = urlsplit(decided.redirect_uri)
    query = [*parse_qsl(address.query, keep_blank_values=True), *answer.items(), ("iss", issuer)]
    return address._replace(query=urlencode(query)).geturl()


def not_for_one_line(character: str) -> bool:
    """Control and format characters, which cover the ones that turn the direction of text, and
    the separators that break a line."""
    return unicodedata.category(character) in {"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"}


def in_one_form(netloc: str) -> bool:
    """Lower case and ASCII, so that a host is drawn as itself. The caller converts; a name that
    arrives otherwise is refused, because two spellings of one host are two hosts on a screen."""
    host = urlsplit(f"//{netloc}").hostname or ""
    return netloc.isascii() and netloc == netloc.lower() and 0 < len(host) <= MOST_HOST


def host_of(address: str) -> str:
    return urlsplit(address).hostname or ""


def is_loopback(host: str) -> bool:
    """Whether the answer stays on the user's own device, where nothing proves who receives it."""
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return host == "localhost"
