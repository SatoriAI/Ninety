"""What a scheduled job runs once a day: `python -m server.worker.clean_up`."""

from datetime import UTC, datetime

from server.config.settings import Settings
from server.domain.database import session_factory
from server.domain.webhooks.recording import delete_expired_recordings


def main() -> None:
    with session_factory(Settings()).begin() as session:
        delete_expired_recordings(session, datetime.now(UTC))


if __name__ == "__main__":
    main()
