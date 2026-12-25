"""Say of each routine of a change whether a write of it may have reached Hevy."""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("change_routines", sa.Column("may_have_written", sa.Boolean(), nullable=True))
    # Nobody knows any more which of them Hevy refused, and then the first reading has to stay.
    op.execute("UPDATE change_routines SET may_have_written = read_at IS NOT NULL")
    op.alter_column("change_routines", "may_have_written", nullable=False)
    op.create_check_constraint(
        "read_before_sent", "change_routines", "NOT may_have_written OR read_at IS NOT NULL"
    )


def downgrade() -> None:
    op.drop_constraint("read_before_sent", "change_routines", type_="check")
    op.drop_column("change_routines", "may_have_written")
