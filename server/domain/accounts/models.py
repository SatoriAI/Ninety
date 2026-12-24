from datetime import datetime
from typing import Literal

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Identity, String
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
    __table_args__ = (CheckConstraint("kind IN ('user', 'assistant')", name="known_kind"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    account_id: Mapped[int] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), index=True
    )
    token_digest: Mapped[bytes] = mapped_column(unique=True)
    kind: Mapped[SessionKind] = mapped_column(String)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
