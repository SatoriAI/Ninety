"""Add the changes that were made, with what became of each routine."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint("proposal_with_account", "proposals", ["id", "account_id"])
    op.create_table(
        "changes",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("applied_by", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("proposal_id", sa.BigInteger(), nullable=True),
        sa.Column("workout_id", sa.BigInteger(), nullable=True),
        sa.Column("undoes", sa.BigInteger(), nullable=True),
        sa.Column(
            "state_before",
            postgresql.JSONB(),
            nullable=True,
        ),
        sa.Column(
            "preferences_before",
            postgresql.JSONB(),
            nullable=True,
        ),
        sa.Column("demo_before", sa.Boolean(), nullable=True),
        sa.Column("routines_before", postgresql.JSONB(), nullable=False),
        sa.Column("result", postgresql.JSONB(), nullable=False),
        sa.Column("preferences_after", postgresql.JSONB(), nullable=False),
        sa.Column("demo_after", sa.Boolean(), nullable=False),
        sa.CheckConstraint("(proposal_id IS NULL) = (kind = 'undo')", name="proposal_unless_undo"),
        sa.CheckConstraint("(undoes IS NOT NULL) = (kind = 'undo')", name="undoes_when_undo"),
        sa.CheckConstraint("applied_by IN ('user', 'assistant', 'ninety')", name="known_actor"),
        sa.CheckConstraint(
            "kind IN ('workout', 'count_anyway', 'skip', 'training_max', 'preferences', 'program',"
            " 'undo')",
            name="known_change_kind",
        ),
        sa.CheckConstraint(
            "state_before IS NOT NULL OR kind = 'program'", name="only_a_program_comes_first"
        ),
        sa.CheckConstraint(
            "num_nonnulls(state_before, preferences_before, demo_before) IN (0, 3)",
            name="program_before_is_whole",
        ),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["proposal_id", "account_id"],
            ["proposals.id", "proposals.account_id"],
            name="proposal_of_the_account",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["undoes", "account_id"],
            ["changes.id", "changes.account_id"],
            name="undone_of_the_account",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workout_id", "account_id"],
            ["workouts.id", "workouts.account_id"],
            name="workout_of_the_account",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("id", "account_id"),
        sa.UniqueConstraint("proposal_id"),
        sa.UniqueConstraint("undoes"),
    )
    op.create_index("ix_changes_newest", "changes", ["account_id", "id"], unique=False)
    op.create_table(
        "change_routines",
        sa.Column("change_id", sa.BigInteger(), nullable=False),
        sa.Column("session", sa.String(), nullable=False),
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("hevy", sa.String(), nullable=False),
        sa.Column("failure", sa.String(), nullable=True),
        sa.Column("pending_since", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tried_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("written_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created", sa.Boolean(), nullable=True),
        sa.Column("replaced", postgresql.JSONB(), nullable=True),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("differed", sa.Boolean(), nullable=True),
        sa.CheckConstraint("(failure IS NOT NULL) = (hevy = 'failed')", name="failure_when_failed"),
        sa.CheckConstraint(
            "(pending_since IS NOT NULL) = (hevy = 'pending')", name="since_when_pending"
        ),
        sa.CheckConstraint(
            "failure IN ('hevy_routine_limit', 'hevy_not_connected', 'hevy_refused',"
            " 'hevy_unavailable')",
            name="known_failure",
        ),
        sa.CheckConstraint("hevy <> 'written' OR read_at IS NOT NULL", name="read_before_written"),
        sa.CheckConstraint("hevy IN ('written', 'pending', 'failed')", name="known_hevy_write"),
        sa.CheckConstraint(
            "num_nonnulls(written_at, created) = CASE WHEN hevy = 'written' THEN 2 ELSE 0 END",
            name="result_when_written",
        ),
        sa.CheckConstraint(
            "(read_at IS NULL) = (differed IS NULL) AND (replaced IS NULL OR read_at IS NOT NULL)",
            name="read_before_replaced",
        ),
        sa.ForeignKeyConstraint(
            ["change_id", "account_id"], ["changes.id", "changes.account_id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("change_id", "session"),
    )
    op.add_column(
        "program_routines", sa.Column("writing_since", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_foreign_key(
        "owed_by_a_change",
        "program_routines",
        "changes",
        ["change_id", "account_id"],
        ["id", "account_id"],
        ondelete="CASCADE",
    )


def downgrade() -> None:
    op.drop_constraint("owed_by_a_change", "program_routines", type_="foreignkey")
    op.drop_column("program_routines", "writing_since")
    op.drop_table("change_routines")
    op.drop_index("ix_changes_newest", table_name="changes")
    op.drop_table("changes")
    op.drop_constraint("proposal_with_account", "proposals", type_="unique")
    # Their routines name a change that is gone, and a later upgrade would refuse them. A program
    # cannot be read without its routines, and no code from before this migration made one.
    op.execute("DELETE FROM programs")
