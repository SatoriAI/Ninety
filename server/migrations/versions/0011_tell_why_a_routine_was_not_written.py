"""Tell a routine that a newer change took over, and one that Ninety declined to write, from one
that Hevy did not take. What is stored keeps the reason it has."""

from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

TABLES = ("program_routines", "change_routines")
BEFORE = "'hevy_routine_limit', 'hevy_not_connected', 'hevy_refused', 'hevy_unavailable'"
AFTER = f"{BEFORE}, 'taken_over', 'not_written_by_ninety'"


def allow(failures: str) -> None:
    for table in TABLES:
        op.drop_constraint("known_failure", table, type_="check")
        op.create_check_constraint("known_failure", table, f"failure IN ({failures})")


def upgrade() -> None:
    allow(AFTER)


def downgrade() -> None:
    # What these two were called before there was a word for them.
    for table in TABLES:
        op.execute(
            f"UPDATE {table} SET failure = CASE failure WHEN 'taken_over' THEN 'hevy_unavailable'"
            " ELSE 'hevy_refused' END WHERE failure IN ('taken_over', 'not_written_by_ninety')"
        )
    allow(BEFORE)
