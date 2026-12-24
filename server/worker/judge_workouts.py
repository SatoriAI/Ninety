"""The worker: `python -m server.worker.judge_workouts`. Turns the workouts Hevy announces into
proposals until it is told to stop."""

import logging
import signal
from base64 import b64decode
from collections.abc import Callable
from datetime import UTC, datetime
from functools import partial
from threading import Event

from sqlalchemy.exc import SQLAlchemyError

from server.api.app import hevy_for
from server.config.settings import Settings
from server.domain.accounts.sealing import TokenSealer
from server.domain.database import session_factory
from server.domain.workouts.draining import drain
from server.hevy.api import HevyApi, HevyApiClient
from server.hevy.api_stub import HevyApiStub

logger = logging.getLogger(__name__)

PAUSE_SECONDS = 5


def hevy_reads_for(settings: Settings) -> HevyApi:
    # The tokens of a local sign-in are made up, and are nothing to send to Hevy.
    return HevyApiStub() if settings.hevy_client_id is None else HevyApiClient()


def run(work: Callable[[datetime], None], stop: Event) -> None:
    """Told to stop, it finishes what it has begun."""
    while not stop.is_set():
        try:
            work(datetime.now(UTC))
        except SQLAlchemyError as error:
            logger.warning("The database failed the worker: %s", type(error).__name__)
        stop.wait(PAUSE_SECONDS)


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    settings = Settings()
    stop = Event()
    for signal_number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signal_number, lambda *_: stop.set())
    sealer = TokenSealer(b64decode(settings.token_encryption_key.get_secret_value()))
    work = partial(
        drain, session_factory(settings), hevy_for(settings), sealer, hevy_reads_for(settings)
    )
    run(work, stop)


if __name__ == "__main__":
    main()
