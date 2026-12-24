"""Keep what a routine held before a change first touched it, and find what is pending."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("change_routines", sa.Column("held_before", postgresql.JSONB(), nullable=True))
    # The last reading is the only one there is. It is also the first where one try was enough.
    op.execute("UPDATE change_routines SET held_before = replaced")
    op.create_check_constraint(
        "read_before_held", "change_routines", "held_before IS NULL OR read_at IS NOT NULL"
    )
    op.create_index(
        "ix_change_routines_pending",
        "change_routines",
        ["account_id", "session"],
        unique=False,
        postgresql_where="hevy = 'pending'",
    )


def downgrade() -> None:
    op.drop_index(
        "ix_change_routines_pending",
        table_name="change_routines",
        postgresql_where="hevy = 'pending'",
    )
    op.drop_constraint("read_before_held", "change_routines", type_="check")
    op.drop_column("change_routines", "held_before")
