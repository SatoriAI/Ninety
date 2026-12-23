"""Add webhook recordings."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "webhook_recordings",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("body", sa.LargeBinary(), nullable=False),
        sa.Column("headers", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("signature_valid", sa.Boolean(), nullable=True),
        sa.Column("hevy_workout_id", sa.String(), nullable=True),
        sa.Column("hevy_user_id", sa.String(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    # For the retention delete. None on the workout or user ID: nothing looks a recording up by
    # them yet, and the task that does adds its own.
    op.create_index(
        op.f("ix_webhook_recordings_received_at"), "webhook_recordings", ["received_at"]
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_webhook_recordings_received_at"), table_name="webhook_recordings")
    op.drop_table("webhook_recordings")
