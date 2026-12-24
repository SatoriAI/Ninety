"""Add account settings, programs and their routines, and proposals."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "account_settings",
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("automatic", sa.Boolean(), nullable=False),
        sa.Column("mcp_writes", sa.Boolean(), nullable=False),
        sa.Column("paused", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("account_id"),
    )
    op.create_table(
        "programs",
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("state", postgresql.JSONB(), nullable=False),
        sa.Column("preferences", postgresql.JSONB(), nullable=False),
        sa.Column(
            "program",
            sa.String(),
            sa.Computed("state ->> 'program'", persisted=True),
            nullable=False,
        ),
        sa.Column(
            "revision",
            sa.Integer(),
            sa.Computed("(state ->> 'revision')::integer", persisted=True),
            nullable=False,
        ),
        sa.Column("demo", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("program IN ('531')", name="known_program"),
        sa.CheckConstraint("version >= 1", name="version_from_1"),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("account_id"),
    )
    op.create_table(
        "proposals",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("origin", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("workout_id", sa.BigInteger(), nullable=True),
        sa.Column("program_version", sa.Integer(), nullable=False),
        sa.Column("asked", postgresql.JSONB(), nullable=False),
        sa.Column(
            "state_before",
            postgresql.JSONB(none_as_null=True),
            nullable=True,
        ),
        sa.Column(
            "preferences_before",
            postgresql.JSONB(none_as_null=True),
            nullable=True,
        ),
        sa.Column("routines_before", postgresql.JSONB(), nullable=False),
        sa.Column("result", postgresql.JSONB(), nullable=False),
        sa.Column("preferences_after", postgresql.JSONB(), nullable=False),
        sa.Column("demo_after", sa.Boolean(), nullable=False),
        sa.CheckConstraint(
            "(decided_at IS NOT NULL) = (status IN ('applied', 'rejected'))",
            name="time_when_decided",
        ),
        sa.CheckConstraint("(origin = 'workout') = (kind = 'workout')", name="workout_origin"),
        sa.CheckConstraint(
            "(workout_id IS NOT NULL) = (kind IN ('workout', 'count_anyway'))",
            name="workout_when_judged",
        ),
        sa.CheckConstraint(
            "kind IN ('workout', 'count_anyway', 'skip', 'training_max', 'preferences', 'program')",
            name="known_proposal_kind",
        ),
        sa.CheckConstraint("origin IN ('workout', 'user', 'assistant')", name="known_origin"),
        sa.CheckConstraint(
            "program_version > 0 OR (program_version = 0 AND kind = 'program')",
            name="program_comes_first",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'applied', 'rejected', 'stale')", name="known_status"
        ),
        sa.CheckConstraint(
            "num_nonnulls(state_before, preferences_before)"
            " = CASE WHEN program_version = 0 THEN 0 ELSE 2 END",
            name="before_when_program",
        ),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("id", "account_id", "status"),
    )
    op.create_index("ix_proposals_newest", "proposals", ["account_id", "id"], unique=False)
    op.create_table(
        "program_routines",
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("session", sa.String(), nullable=False),
        sa.Column("change_id", sa.BigInteger(), nullable=False),
        sa.Column("hevy", sa.String(), nullable=False),
        sa.Column("failure", sa.String(), nullable=True),
        sa.Column(
            "written_plan",
            postgresql.JSONB(none_as_null=True),
            nullable=True,
        ),
        sa.Column("written_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("(failure IS NOT NULL) = (hevy = 'failed')", name="failure_when_failed"),
        sa.CheckConstraint(
            "failure IN ('hevy_routine_limit', 'hevy_not_connected', 'hevy_refused',"
            " 'hevy_unavailable')",
            name="known_failure",
        ),
        sa.CheckConstraint("hevy <> 'written' OR written_at IS NOT NULL", name="written_has_time"),
        sa.CheckConstraint("hevy IN ('written', 'pending', 'failed')", name="known_hevy_write"),
        sa.CheckConstraint(
            "num_nonnulls(written_plan, written_at) IN (0, 2)", name="plan_with_time"
        ),
        sa.ForeignKeyConstraint(["account_id"], ["programs.account_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("account_id", "session"),
    )
    op.create_table(
        "proposal_tracks",
        sa.Column("proposal_id", sa.BigInteger(), nullable=False),
        sa.Column("track", sa.String(), nullable=False),
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.ForeignKeyConstraint(
            ["proposal_id", "account_id", "status"],
            ["proposals.id", "proposals.account_id", "proposals.status"],
            onupdate="CASCADE",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("proposal_id", "track"),
    )
    op.create_index(
        "one_pending_proposal_per_track",
        "proposal_tracks",
        ["account_id", "track"],
        unique=True,
        postgresql_where="status = 'pending'",
    )


def downgrade() -> None:
    op.drop_table("proposal_tracks")
    op.drop_table("program_routines")
    op.drop_table("proposals")
    op.drop_table("programs")
    op.drop_table("account_settings")
