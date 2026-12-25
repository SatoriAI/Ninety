from datetime import datetime
from typing import Literal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from server.domain.base import Base

# An assistant's token opens fewer operations than the user's own.
type SessionKind = Literal["user", "assistant"]


class Account(Base):
    __tablename__ = "accounts"
    __table_args__ = (CheckConstraint("hevy_user_id <> ''", name="hevy_user_id_not_empty"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    hevy_user_id: Mapped[str] = mapped_column(unique=True)


class OwnedByAccount:
    """What `AccountRows` can look up: a row that belongs to one account."""

    account_id: Mapped[int]


class HevyConnection(OwnedByAccount, Base):
    """The Hevy tokens of an account, or since when Hevy has not accepted them."""

    __tablename__ = "hevy_connections"
    __table_args__ = (
        CheckConstraint(
            "num_nonnulls(sealed_tokens, key_id, access_expires_at)"
            " = CASE WHEN lost_at IS NULL THEN 3 ELSE 0 END",
            name="tokens_until_lost",
        ),
        CheckConstraint("octet_length(sealed_tokens) > 0", name="tokens_not_empty"),
    )

    # The primary key is also what allows an account no second set of tokens.
    account_id: Mapped[int] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True
    )
    sealed_tokens: Mapped[bytes | None]
    key_id: Mapped[str | None]
    access_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lost_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SignIn(Base):
    """An unfinished sign-in. It holds `state` until Hevy sends the browser back, and then a code
    and the tokens until the client that started it asks for its session."""

    __tablename__ = "sign_ins"
    __table_args__ = (
        CheckConstraint(
            "num_nonnulls(code_digest, hevy_user_id, sealed_tokens, key_id, access_expires_at)"
            " IN (0, 5)",
            name="tokens_with_code",
        ),
        CheckConstraint("hevy_user_id <> ''", name="hevy_user_id_not_empty"),
        CheckConstraint("octet_length(sealed_tokens) > 0", name="tokens_not_empty"),
        CheckConstraint("state_digest IS NULL OR code_digest IS NULL", name="state_before_code"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    # Null once it was used. No row can be found by it a second time.
    state_digest: Mapped[bytes | None] = mapped_column(unique=True)
    challenge: Mapped[str]
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    code_digest: Mapped[bytes | None] = mapped_column(unique=True)
    hevy_user_id: Mapped[str | None]
    sealed_tokens: Mapped[bytes | None]
    key_id: Mapped[str | None]
    access_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AccountSession(OwnedByAccount, Base):
    __tablename__ = "sessions"
    __table_args__ = (
        CheckConstraint("kind IN ('user', 'assistant')", name="known_kind"),
        CheckConstraint("grant_id IS NULL OR kind = 'assistant'", name="grant_of_an_assistant"),
        # The account beside the ID, so that a session can only be bound to its own account's.
        ForeignKeyConstraint(
            ["grant_id", "account_id"],
            ["assistant_grants.id", "assistant_grants.account_id"],
            name="grant_of_the_account",
            ondelete="CASCADE",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    account_id: Mapped[int] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), index=True
    )
    token_digest: Mapped[bytes] = mapped_column(unique=True)
    kind: Mapped[SessionKind] = mapped_column(String)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    # Set for a token that is bound to `/mcp`: the REST API takes only a session without one.
    grant_id: Mapped[int | None] = mapped_column(BigInteger, index=True)


# `ninety:write` is named in the contract and granted to nobody: no row can carry it.
GRANTED_SCOPES = (
    "cardinality(scopes) > 0 AND scopes <@ ARRAY['ninety:read', 'ninety:propose']::varchar[]"
)


class AssistantRequest(Base):
    """An authorization that is not finished. It holds a handle until the user decides, and then a
    code until the assistant exchanges it. Before the decision it belongs to nobody."""

    __tablename__ = "assistant_requests"
    __table_args__ = (
        CheckConstraint("num_nonnulls(handle_digest, code_digest) = 1", name="handle_or_code"),
        CheckConstraint(
            "num_nonnulls(account_id, code_digest) IN (0, 2)", name="code_with_account"
        ),
        CheckConstraint(GRANTED_SCOPES, name="granted_scopes"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    # Null once it was decided. No row can be found by it a second time.
    handle_digest: Mapped[bytes | None] = mapped_column(unique=True)
    client_id: Mapped[str]
    client_name: Mapped[str]
    redirect_uri: Mapped[str]
    # The client's own value, returned to it unchanged. It is no secret of ours.
    state: Mapped[str | None]
    code_challenge: Mapped[str]
    scopes: Mapped[list[str]] = mapped_column(ARRAY(String))
    resource: Mapped[str]
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    account_id: Mapped[int | None] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), index=True
    )
    code_digest: Mapped[bytes | None] = mapped_column(unique=True)


class AssistantGrant(OwnedByAccount, Base):
    """An assistant a user connected: the record of the consent. Its session is the token."""

    __tablename__ = "assistant_grants"
    __table_args__ = (
        CheckConstraint(GRANTED_SCOPES, name="granted_scopes"),
        # What a session that is bound to a grant references.
        UniqueConstraint("id", "account_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    account_id: Mapped[int] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), index=True
    )
    client_id: Mapped[str]
    client_name: Mapped[str]
    scopes: Mapped[list[str]] = mapped_column(ARRAY(String))
    resource: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
