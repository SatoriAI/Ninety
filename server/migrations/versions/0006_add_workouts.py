"""Add what Ninety decided about each workout, which its proposals name."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "workouts",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("hevy_id", sa.String(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("held", sa.String(), nullable=True),
        sa.Column("session", sa.String(), nullable=True),
        sa.Column("verdicts", postgresql.JSONB(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("queued_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("not_before", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "(queued_at IS NOT NULL) = (status = 'queued')", name="time_when_queued"
        ),
        sa.CheckConstraint(
            "(source = 'hevy') = (hevy_id IS NOT NULL)", name="hevy_id_when_from_hevy"
        ),
        sa.CheckConstraint(
            "CASE status WHEN 'held' THEN held IS NOT NULL WHEN 'proposed' THEN true"
            " ELSE held IS NULL END",
            name="reason_when_held",
        ),
        sa.CheckConstraint(
            "held IN ('not_ninety', 'stale', 'partial', 'off_plan', 'missed_reps', 'paused',"
            " 'awaiting_decision', 'no_program')",
            name="known_held",
        ),
        sa.CheckConstraint("hevy_id ~ '^[A-Za-z0-9_-]{1,64}$'", name="workout_id_fits_a_path"),
        sa.CheckConstraint(
            "session IN ('overhead_press', 'deadlift', 'bench_press', 'squat')",
            name="known_session",
        ),
        sa.CheckConstraint("source IN ('hevy', 'demo')", name="known_source"),
        sa.CheckConstraint(
            "started_at IS NOT NULL OR status IN ('queued', 'failed')", name="start_once_read"
        ),
        sa.CheckConstraint(
            "status = 'queued' OR (not_before IS NULL AND attempts = 0)", name="waits_when_queued"
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'held', 'proposed', 'counted', 'rejected', 'undone', 'failed')",
            name="known_workout_status",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(verdicts) = 'array'"
            """ AND NOT jsonb_path_exists(verdicts, '$[*] ? (@.type() != "object")')"""
            " AND NOT jsonb_path_exists(verdicts, '$[*].keyvalue() ? (!("
            '(@.value.type() == "null" && (@.key == "outcome" || @.key == "held"'
            ' || @.key == "explanation"))'
            ' || (@.value.type() == "string" && (@.key == "explanation"'
            ' || (@.key == "track" && @.value like_regex "^[a-z_]+$")'
            ' || (@.key == "outcome" && (@.value == "complete" || @.value == "complete_missed"'
            ' || @.value == "skipped"))'
            ' || (@.key == "held" && (@.value == "not_ninety" || @.value == "stale"'
            ' || @.value == "partial" || @.value == "off_plan" || @.value == "missed_reps"))'
            "))))')",
            name="only_verdicts",
        ),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("account_id", "hevy_id", name="one_record_per_workout"),
        sa.UniqueConstraint("id", "account_id", name="workout_with_account"),
    )
    op.create_index(
        "ix_workouts_queued", "workouts", ["id"], unique=False, postgresql_where="status = 'queued'"
    )
    op.create_index(
        "ix_proposals_pending",
        "proposals",
        ["expires_at"],
        unique=False,
        postgresql_where="status = 'pending'",
    )
    op.create_index(
        "one_pending_proposal_per_workout",
        "proposals",
        ["workout_id"],
        unique=True,
        postgresql_where="status = 'pending' AND origin <> 'assistant'",
    )
    op.create_foreign_key(
        "workout_of_the_account",
        "proposals",
        "workouts",
        ["workout_id", "account_id"],
        ["id", "account_id"],
        ondelete="CASCADE",
    )


def downgrade() -> None:
    op.drop_constraint("workout_of_the_account", "proposals", type_="foreignkey")
    op.drop_index(
        "one_pending_proposal_per_workout",
        table_name="proposals",
        postgresql_where="status = 'pending' AND origin <> 'assistant'",
    )
    op.drop_index(
        "ix_proposals_pending", table_name="proposals", postgresql_where="status = 'pending'"
    )
    op.drop_index("ix_workouts_queued", table_name="workouts", postgresql_where="status = 'queued'")
    # They name a workout that is gone, and a later upgrade would refuse them.
    op.execute("DELETE FROM proposals WHERE workout_id IS NOT NULL")
    op.drop_table("workouts")
