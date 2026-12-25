"""What a scheduled job runs once a day: `python -m server.worker.clean_up`."""

import logging
from datetime import UTC, datetime

from server.config.settings import Settings
from server.domain.accounts.assistant_grants import (
    delete_expired_grants,
    delete_expired_requests,
)
from server.domain.accounts.removing import delete_abandoned_accounts
from server.domain.accounts.sessions import delete_expired_sessions
from server.domain.accounts.signing_in import delete_expired_sign_ins
from server.domain.database import session_factory
from server.domain.hevy_routines.copying import delete_old_copies
from server.domain.webhooks.recording import delete_expired_recordings
from server.domain.workouts.forgetting import delete_records_of_other_workouts

STEPS = (
    delete_expired_recordings,
    # After the recordings, which these records outlive.
    delete_records_of_other_workouts,
    delete_expired_sign_ins,
    delete_expired_sessions,
    delete_expired_requests,
    delete_expired_grants,
    delete_old_copies,
)


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    sessions, now = session_factory(Settings()), datetime.now(UTC)
    delete_abandoned_accounts(sessions, now)
    for step in STEPS:
        # Each on its own: with the rows of one table locked while it waits for those of another, it
        # and the removal of an account could wait for each other.
        with sessions.begin() as session:
            step(session, now)


if __name__ == "__main__":
    main()
