"""The worker: `python -m server.worker.finish_changes`. Writes the routines that accepted changes
still owe until it is told to stop."""

import logging
import signal
from base64 import b64decode
from datetime import UTC, datetime
from threading import Event

from server.api.app import hevy_door_for, hevy_for
from server.config.settings import Settings
from server.domain.accounts.sealing import TokenSealer
from server.domain.changes.retrying import finish_what_waits
from server.domain.database import session_factory
from server.worker.judge_workouts import run


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    settings = Settings()
    stop = Event()
    for signal_number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signal_number, lambda *_: stop.set())
    sealer = TokenSealer(b64decode(settings.token_encryption_key.get_secret_value()))
    sessions, door = session_factory(settings), hevy_door_for(hevy_for(settings), sealer)
    # A round can take minutes, so each routine asks for the time itself.
    run(lambda _: finish_what_waits(sessions, door.gate, lambda: datetime.now(UTC)), stop)


if __name__ == "__main__":
    main()
