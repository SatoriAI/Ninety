"""Add accounts, their Hevy tokens, sign-ins and sessions."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "accounts",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("hevy_user_id", sa.String(), nullable=False),
        sa.CheckConstraint("hevy_user_id <> ''", name="hevy_user_id_not_empty"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("hevy_user_id"),
    )
    op.create_table(
        "hevy_connections",
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("sealed_tokens", sa.LargeBinary(), nullable=True),
        sa.Column("key_id", sa.String(), nullable=True),
        sa.Column("access_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lost_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "num_nonnulls(sealed_tokens, key_id, access_expires_at)"
            " = CASE WHEN lost_at IS NULL THEN 3 ELSE 0 END",
            name="tokens_until_lost",
        ),
        sa.CheckConstraint("octet_length(sealed_tokens) > 0", name="tokens_not_empty"),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("account_id"),
    )
    op.create_table(
        "sign_ins",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("state_digest", sa.LargeBinary(), nullable=True),
        sa.Column("challenge", sa.String(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("code_digest", sa.LargeBinary(), nullable=True),
        sa.Column("hevy_user_id", sa.String(), nullable=True),
        sa.Column("sealed_tokens", sa.LargeBinary(), nullable=True),
        sa.Column("key_id", sa.String(), nullable=True),
        sa.Column("access_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "num_nonnulls(code_digest, hevy_user_id, sealed_tokens, key_id, access_expires_at)"
            " IN (0, 5)",
            name="tokens_with_code",
        ),
        sa.CheckConstraint("hevy_user_id <> ''", name="hevy_user_id_not_empty"),
        sa.CheckConstraint("octet_length(sealed_tokens) > 0", name="tokens_not_empty"),
        sa.CheckConstraint("state_digest IS NULL OR code_digest IS NULL", name="state_before_code"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code_digest"),
        sa.UniqueConstraint("state_digest"),
    )
    op.create_index(op.f("ix_sign_ins_expires_at"), "sign_ins", ["expires_at"])
    op.create_table(
        "sessions",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("token_digest", sa.LargeBinary(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("kind IN ('user', 'assistant')", name="known_kind"),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_digest"),
    )
    op.create_index(op.f("ix_sessions_account_id"), "sessions", ["account_id"])
    op.create_index(op.f("ix_sessions_expires_at"), "sessions", ["expires_at"])


def downgrade() -> None:
    op.drop_table("sessions")
    op.drop_table("sign_ins")
    op.drop_table("hevy_connections")
    op.drop_table("accounts")
