"""Add the copy of what a user had in Hevy, and the folder and routines Ninety created there."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "hevy_copies",
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("taken_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("routines", postgresql.JSONB(), nullable=False),
        sa.Column("folders", postgresql.JSONB(), nullable=False),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("account_id"),
    )
    op.create_table(
        "hevy_exercises",
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("lift", sa.String(), nullable=False),
        sa.Column("template_id", sa.String(), nullable=False),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("account_id", "lift"),
    )
    op.create_table(
        "hevy_folders",
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("hevy_id", sa.BigInteger(), nullable=True),
        sa.Column("attempted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("num_nonnulls(hevy_id, attempted_at) <= 1", name="attempt_until_known"),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("account_id"),
    )
    op.create_table(
        "hevy_routines",
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("session", sa.String(), nullable=False),
        sa.Column("hevy_id", sa.String(), nullable=True),
        sa.Column("code", sa.String(), nullable=False),
        sa.Column("attempted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("named_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("named_at IS NULL OR hevy_id IS NOT NULL", name="named_when_known"),
        sa.CheckConstraint("num_nonnulls(hevy_id, attempted_at) <= 1", name="attempt_until_known"),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("account_id", "session"),
        sa.UniqueConstraint("account_id", "hevy_id", name="one_session_per_routine"),
    )


def downgrade() -> None:
    op.drop_table("hevy_routines")
    op.drop_table("hevy_folders")
    op.drop_table("hevy_exercises")
    op.drop_table("hevy_copies")
