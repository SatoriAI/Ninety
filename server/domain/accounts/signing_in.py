"""Signing in with Hevy, in the three steps `docs/API.md` describes."""

import hmac
import logging
from base64 import urlsafe_b64encode
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from hashlib import sha256

from pydantic import SecretStr
from sqlalchemy import delete, func, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from server.domain.accounts.models import Account, AccountSession, HevyConnection, SignIn
from server.domain.accounts.sealing import TokenSealer
from server.domain.accounts.secret_values import as_bytes, digest, new_secret
from server.domain.accounts.sessions import SESSION_LIFETIME
from server.hevy.errors import HevyError, HevyUnavailable
from server.hevy.oauth import Grant, HevyOAuth

logger = logging.getLogger(__name__)

# Hevy's own code lives for 10 minutes, and the user reads a consent page before that.
SIGN_IN_LIFETIME = timedelta(minutes=15)
# The return page sends the code at once.
CODE_LIFETIME = timedelta(minutes=2)


class SignInError(StrEnum):
    ACCESS_DENIED = "access_denied"
    SIGN_IN_EXPIRED = "sign_in_expired"
    HEVY_UNAVAILABLE = "hevy_unavailable"
    SIGN_IN_FAILED = "sign_in_failed"


@dataclass(frozen=True)
class StartedSignIn:
    consent_url: str
    expires_at: datetime


@dataclass(frozen=True)
class IssuedSession:
    token: SecretStr
    session: AccountSession


def start_sign_in(
    session: Session, hevy: HevyOAuth, challenge: str, now: datetime
) -> StartedSignIn:
    # The daily clean-up alone would keep the tokens of an abandoned sign-in for up to a day.
    delete_expired_sign_ins(session, now)
    state = new_secret()
    expires_at = now + SIGN_IN_LIFETIME
    session.add(SignIn(state_digest=digest(state), challenge=challenge, expires_at=expires_at))
    return StartedSignIn(hevy.consent_url(state), expires_at)


def complete_authorization(
    sessions: sessionmaker[Session],
    hevy: HevyOAuth,
    sealer: TokenSealer,
    now: datetime,
    *,
    state: str | None,
    code: str | None,
    error: str | None,
) -> SecretStr | SignInError:
    """Return the code for `finish_sign_in`, or why there is none.

    The one exception to "domain functions never commit": no connection may wait for Hevy, so
    `state` is spent in a transaction before the exchange, and what the exchange gave is stored
    in another."""
    if state is None:
        # Hevy does not document whether it sends `state` back with an error. Without it the
        # sign-in cannot be found, and it stays until it expires.
        denied = error == "access_denied"
        return SignInError.ACCESS_DENIED if denied else SignInError.SIGN_IN_EXPIRED
    with sessions.begin() as session:
        sign_in_id = spend_state(session, state, now)
    if sign_in_id is None:
        return SignInError.SIGN_IN_EXPIRED
    outcome = ask_for_grant(hevy, code, error)
    with sessions.begin() as session:
        if isinstance(outcome, SignInError):
            session.execute(delete(SignIn).where(SignIn.id == sign_in_id))
            return outcome
        return keep_grant(session, sealer, sign_in_id, outcome, now)


def spend_state(session: Session, state: str, now: datetime) -> int | None:
    # One statement, so that of two callbacks with the same `state` only one finds it.
    return session.scalar(
        update(SignIn)
        .where(SignIn.state_digest == digest(state), SignIn.expires_at > now)
        .values(state_digest=None)
        .returning(SignIn.id)
    )


def ask_for_grant(hevy: HevyOAuth, code: str | None, error: str | None) -> Grant | SignInError:
    if error == "access_denied":
        return SignInError.ACCESS_DENIED
    if not code:
        return SignInError.SIGN_IN_FAILED
    try:
        return hevy.exchange(code)
    except HevyUnavailable as failure:
        logger.warning("Signing in: %s", failure)
        return SignInError.HEVY_UNAVAILABLE
    except HevyError as failure:
        logger.warning("Signing in: %s", failure)
        return SignInError.SIGN_IN_FAILED


def keep_grant(
    session: Session, sealer: TokenSealer, sign_in_id: int, grant: Grant, now: datetime
) -> SecretStr | SignInError:
    code = new_secret()
    sealed = sealer.seal(grant.tokens, grant.hevy_user_id)
    kept = session.scalar(
        update(SignIn)
        .where(SignIn.id == sign_in_id)
        .values(
            code_digest=digest(code),
            expires_at=func.least(SignIn.expires_at, now + CODE_LIFETIME),
            hevy_user_id=grant.hevy_user_id,
            sealed_tokens=sealed.ciphertext,
            key_id=sealed.key_id,
            access_expires_at=now + grant.expires_in,
        )
        .returning(SignIn.id)
    )
    # The clean-up can have deleted it while Hevy was answering.
    return SignInError.SIGN_IN_EXPIRED if kept is None else SecretStr(code)


def finish_sign_in(
    session: Session, code: str, verifier: str, now: datetime
) -> IssuedSession | None:
    """Return the new session, or None when the code or the verifier is wrong.

    A refusal is returned and not raised, because raising would undo the deletion that spends
    the code."""
    sign_in = session.scalar(
        delete(SignIn).where(SignIn.code_digest == digest(code)).returning(SignIn)
    )
    if sign_in is None or sign_in.expires_at <= now:
        return None
    # Constant time, so the answer does not say how much of a guess was right. No test sees that.
    # Bytes, because the comparison raises for text outside ASCII, which would undo the deletion.
    if not hmac.compare_digest(as_bytes(challenge_of(verifier)), as_bytes(sign_in.challenge)):
        return None
    account_id = attach_tokens(session, sign_in)
    token = new_secret()
    created = AccountSession(
        account_id=account_id,
        token_digest=digest(token),
        kind="user",
        expires_at=now + SESSION_LIFETIME,
    )
    session.add(created)
    return IssuedSession(SecretStr(token), created)


def challenge_of(verifier: str) -> str:
    return urlsafe_b64encode(sha256(as_bytes(verifier)).digest()).decode().rstrip("=")


def attach_tokens(session: Session, sign_in: SignIn) -> int:
    """Create the account or find it, and replace whatever tokens it had."""
    owner = {"hevy_user_id": sign_in.hevy_user_id}
    account_id: int = session.execute(
        insert(Account)
        .values(owner)
        # An update that changes nothing: `DO NOTHING` would not return the existing row.
        .on_conflict_do_update(index_elements=["hevy_user_id"], set_=owner)
        .returning(Account.id)
    ).scalar_one()
    connection = {
        "sealed_tokens": sign_in.sealed_tokens,
        "key_id": sign_in.key_id,
        "access_expires_at": sign_in.access_expires_at,
        "lost_at": None,
    }
    session.execute(
        insert(HevyConnection)
        .values(account_id=account_id, **connection)
        .on_conflict_do_update(index_elements=["account_id"], set_=connection)
    )
    return account_id


def delete_expired_sign_ins(session: Session, now: datetime) -> None:
    session.execute(delete(SignIn).where(SignIn.expires_at <= now))
