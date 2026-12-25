"""Keep the routine that an undo wrote in place of a plan."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "program_routines", sa.Column("written_routine", postgresql.JSONB(), nullable=True)
    )
    op.create_check_constraint(
        "routine_of_a_plan",
        "program_routines",
        "written_routine IS NULL OR written_plan IS NOT NULL",
    )


def downgrade() -> None:
    op.drop_constraint("routine_of_a_plan", "program_routines", type_="check")
    op.drop_column("program_routines", "written_routine")
