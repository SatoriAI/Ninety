class HevyError(Exception):
    """Hevy refused the request, or answered with something we cannot use. Not worth repeating."""


class HevyUnavailable(Exception):
    """Hevy did not answer, or asked us to wait. The same request can work later."""
