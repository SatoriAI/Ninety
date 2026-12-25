"""Add what connecting an assistant stores: the unfinished authorizations, the grants, and the
grant a session is bound to."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None

GRANTED_SCOPES = (
    "cardinality(scopes) > 0 AND scopes <@ ARRAY['ninety:read', 'ninety:propose']::varchar[]"
)


def upgrade() -> None:
    op.create_table(
        "assistant_requests",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("handle_digest", sa.LargeBinary(), nullable=True),
        sa.Column("client_id", sa.String(), nullable=False),
        sa.Column("client_name", sa.String(), nullable=False),
        sa.Column("redirect_uri", sa.String(), nullable=False),
        sa.Column("state", sa.String(), nullable=True),
        sa.Column("code_challenge", sa.String(), nullable=False),
        sa.Column("scopes", postgresql.ARRAY(sa.String()), nullable=False),
        sa.Column("resource", sa.String(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("account_id", sa.BigInteger(), nullable=True),
        sa.Column("code_digest", sa.LargeBinary(), nullable=True),
        sa.CheckConstraint("num_nonnulls(handle_digest, code_digest) = 1", name="handle_or_code"),
        sa.CheckConstraint(
            "num_nonnulls(account_id, code_digest) IN (0, 2)", name="code_with_account"
        ),
        sa.CheckConstraint(GRANTED_SCOPES, name="granted_scopes"),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code_digest"),
        sa.UniqueConstraint("handle_digest"),
    )
    op.create_index(op.f("ix_assistant_requests_account_id"), "assistant_requests", ["account_id"])
    op.create_index(op.f("ix_assistant_requests_expires_at"), "assistant_requests", ["expires_at"])
    op.create_table(
        "assistant_grants",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("client_id", sa.String(), nullable=False),
        sa.Column("client_name", sa.String(), nullable=False),
        sa.Column("scopes", postgresql.ARRAY(sa.String()), nullable=False),
        sa.Column("resource", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(GRANTED_SCOPES, name="granted_scopes"),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("id", "account_id"),
    )
    op.create_index(op.f("ix_assistant_grants_account_id"), "assistant_grants", ["account_id"])
    op.create_index(op.f("ix_assistant_grants_expires_at"), "assistant_grants", ["expires_at"])
    op.add_column("sessions", sa.Column("grant_id", sa.BigInteger(), nullable=True))
    op.create_index(op.f("ix_sessions_grant_id"), "sessions", ["grant_id"])
    op.create_foreign_key(
        "grant_of_the_account",
        "sessions",
        "assistant_grants",
        ["grant_id", "account_id"],
        ["id", "account_id"],
        ondelete="CASCADE",
    )
    op.create_check_constraint(
        "grant_of_an_assistant", "sessions", "grant_id IS NULL OR kind = 'assistant'"
    )


def downgrade() -> None:
    # The tokens that were bound to `/mcp` go with their grants: left behind without the binding,
    # they would open the REST API.
    op.execute("DELETE FROM sessions WHERE grant_id IS NOT NULL")
    op.drop_column("sessions", "grant_id")
    op.drop_table("assistant_grants")
    op.drop_table("assistant_requests")
