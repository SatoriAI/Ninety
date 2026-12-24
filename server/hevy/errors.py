class HevyError(Exception):
    """Hevy refused the request, or answered with something we cannot use. Not worth repeating."""


class HevyAccessRefused(HevyError):
    """Hevy does not accept the token it was sent. Only the user can change that, by signing in."""


class HevyUnavailable(Exception):
    """Hevy did not answer, or asked us to wait. The same request can work later."""
