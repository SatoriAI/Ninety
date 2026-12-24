"""What a scheduled job runs once a day: `python -m server.worker.clean_up`."""

from datetime import UTC, datetime

from server.config.settings import Settings
from server.domain.accounts.sessions import delete_expired_sessions
from server.domain.accounts.signing_in import delete_expired_sign_ins
from server.domain.database import session_factory
from server.domain.hevy_routines.copying import delete_old_copies
from server.domain.webhooks.recording import delete_expired_recordings
from server.domain.workouts.forgetting import delete_records_of_other_workouts


def main() -> None:
    with session_factory(Settings()).begin() as session:
        now = datetime.now(UTC)
        delete_expired_recordings(session, now)
        # After the recordings, which these records outlive.
        delete_records_of_other_workouts(session, now)
        delete_expired_sign_ins(session, now)
        delete_expired_sessions(session, now)
        delete_old_copies(session, now)


if __name__ == "__main__":
    main()
