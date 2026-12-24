from datetime import datetime, timedelta

from server.domain.accounts.models import HevyConnection

# How long an account waits for its user to sign in again after Hevy access is lost.
DELETION_DELAY = timedelta(days=30)


def deletion_time(connection: HevyConnection) -> datetime | None:
    return None if connection.lost_at is None else connection.lost_at + DELETION_DELAY
