"""The worker: `python -m server.worker.finish_changes`. Writes the routines that accepted changes
still owe until it is told to stop."""

import logging
import signal
from base64 import b64decode
from datetime import UTC, datetime
from threading import Event

from server.api.app import hevy_for
from server.config.settings import Settings
from server.domain.accounts.sealing import TokenSealer
from server.domain.changes.retrying import finish_what_waits
from server.domain.database import session_factory
from server.domain.hevy_routines.opening import HevyDoor, door_to_hevy, door_to_the_stand_in
from server.hevy.local_stub import LocalHevy
from server.worker.judge_workouts import run


def door_for(settings: Settings) -> HevyDoor:
    hevy = hevy_for(settings)
    sealer = TokenSealer(b64decode(settings.token_encryption_key.get_secret_value()))
    if settings.hevy_client_id is None:
        # The tokens of a local sign-in are made up, and are nothing to send to Hevy.
        return door_to_the_stand_in(hevy, sealer, LocalHevy())
    return door_to_hevy(hevy, sealer)


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    settings = Settings()
    stop = Event()
    for signal_number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signal_number, lambda *_: stop.set())
    sessions, door = session_factory(settings), door_for(settings)
    # A round can take minutes, so each routine asks for the time itself.
    run(lambda _: finish_what_waits(sessions, door.gate, lambda: datetime.now(UTC)), stop)


if __name__ == "__main__":
    main()
