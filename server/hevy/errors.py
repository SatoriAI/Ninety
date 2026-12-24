from datetime import timedelta


class HevyError(Exception):
    """Hevy refused the request, or answered with something we cannot use. Not worth repeating."""


class HevyAccessRefused(HevyError):
    """Hevy does not accept the token it was sent."""


class HevyGone(HevyError):
    """What was to be changed is not in Hevy any more."""


class HevyRoutineLimit(HevyError):
    """A free Hevy account holds no more routines."""


class HevyUnavailable(Exception):
    """Hevy did not answer, or asked us to wait. The same request can work later."""

    def __init__(self, message: str, wait: timedelta | None = None) -> None:
        super().__init__(message)
        # The least time to leave before asking again, where Hevy documents one.
        self.wait = wait
