"""An assistant's access: made from an approved request, bound to one resource, ended by a user."""

import hmac
import logging
import re
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from pydantic import SecretStr
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from server.domain.accounts.assistant_addresses import host_of
from server.domain.accounts.locking import AccountGone, lock_account
from server.domain.accounts.models import AccountSession, AssistantGrant, AssistantRequest
from server.domain.accounts.secret_values import as_bytes, digest, new_secret
from server.domain.accounts.sessions import SESSION_LIFETIME
from server.domain.accounts.signing_in import challenge_of

logger = logging.getLogger(__name__)

# What PKCE allows a verifier to be: its digest alone would let any string through.
VERIFIER = re.compile(r"[A-Za-z0-9._~-]{43,128}")


class Refused(StrEnum):
    """Why a code gave no token, in OAuth's words."""

    INVALID_GRANT = "invalid_grant"
    INVALID_TARGET = "invalid_target"


@dataclass(frozen=True)
class Access:
    """What a token allows where it was verified. No row: the caller's transaction has ended."""

    session_id: int
    account_id: int
    scopes: tuple[str, ...]
    expires_at: datetime


@dataclass(frozen=True)
class Issued:
    token: SecretStr
    access: Access


def redeem_code(
    session: Session,
    now: datetime,
    *,
    code: str,
    verifier: str,
    client_id: str,
    redirect_uri: str,
    resource: str | None,
) -> Issued | Refused:
    """Exchange the code of an approval for the assistant's token.

    The code is deleted in the statement that finds it, whatever comes next. A refusal is returned
    and not raised, because raising would undo that deletion."""
    asked = session.scalar(
        delete(AssistantRequest)
        .where(AssistantRequest.code_digest == digest(code))
        .returning(AssistantRequest)
    )
    # A code is never without its account (`code_with_account`): that check is for the type.
    if asked is None or asked.account_id is None or asked.expires_at <= now:
        return Refused.INVALID_GRANT
    # Constant time and bytes, as for a sign-in: see `finish_sign_in`.
    proven = VERIFIER.fullmatch(verifier) is not None and hmac.compare_digest(
        as_bytes(challenge_of(verifier)), as_bytes(asked.code_challenge)
    )
    if not proven or (client_id, redirect_uri) != (asked.client_id, asked.redirect_uri):
        return Refused.INVALID_GRANT
    if resource is not None and resource != asked.resource:
        return Refused.INVALID_TARGET
    expires_at = now + SESSION_LIFETIME
    grant = AssistantGrant(
        account_id=asked.account_id,
        client_id=asked.client_id,
        client_name=asked.client_name,
        scopes=asked.scopes,
        resource=asked.resource,
        created_at=now,
        expires_at=expires_at,
    )
    session.add(grant)
    session.flush()
    token = new_secret()
    bound = AccountSession(
        account_id=grant.account_id,
        token_digest=digest(token),
        kind="assistant",
        expires_at=expires_at,
        grant_id=grant.id,
    )
    session.add(bound)
    session.flush()
    logger.warning(
        "Grant %s of account %s: an assistant of %s is connected",
        grant.id,
        grant.account_id,
        host_of(grant.client_id),
    )
    access = Access(bound.id, bound.account_id, tuple(grant.scopes), expires_at)
    return Issued(SecretStr(token), access)


def find_access(session: Session, token: str, resource: str, now: datetime) -> Access | None:
    """Who a token at `resource` speaks for. Only a token that was issued for that resource: a
    user's session and a token for anywhere else are nobody's here. That a bound session is an
    assistant's is the constraint `grant_of_an_assistant`."""
    found = session.execute(
        select(AccountSession, AssistantGrant.scopes)
        .join(AssistantGrant, AssistantGrant.id == AccountSession.grant_id)
        .where(
            AccountSession.token_digest == digest(token),
            AccountSession.expires_at > now,
            AssistantGrant.resource == resource,
        )
    ).one_or_none()
    if found is None:
        return None
    bound, scopes = found
    return Access(bound.id, bound.account_id, tuple(scopes), bound.expires_at)


def hold_session(session: Session, account_id: int, session_id: int) -> AccountSession:
    """The session of an assistant, which can have ended since its token was looked up.

    What ends all of an account's takes the account's lock, so this waits for it or goes first. The
    end of one grant does not take it, and waits for the row instead. Either way whatever the caller
    stores in this transaction is stored for an assistant that is still connected."""
    lock_account(session, account_id)
    held = select(AccountSession).where(AccountSession.id == session_id)
    current = session.scalar(held.with_for_update(read=True, key_share=True))
    if current is None:
        raise AccountGone
    return current


def newest_grants(
    session: Session, account_id: int, limit: int, before: int | None, now: datetime
) -> list[AssistantGrant]:
    asked = select(AssistantGrant).where(
        AssistantGrant.account_id == account_id, AssistantGrant.expires_at > now
    )
    if before is not None:
        asked = asked.where(AssistantGrant.id < before)
    return list(session.scalars(asked.order_by(AssistantGrant.id.desc()).limit(limit)))


def end_grant(session: Session, grant: AssistantGrant) -> None:
    """Its session, which is the token, goes with it."""
    logger.warning("Grant %s of account %s was ended", grant.id, grant.account_id)
    session.delete(grant)


def delete_expired_requests(session: Session, now: datetime) -> None:
    session.execute(delete(AssistantRequest).where(AssistantRequest.expires_at <= now))


def delete_expired_grants(session: Session, now: datetime) -> None:
    session.execute(delete(AssistantGrant).where(AssistantGrant.expires_at <= now))
