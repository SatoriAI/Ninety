from server.hevy.errors import HevyError


class Declined(HevyError):
    """Hevy answered, and from its answer Ninety cannot tell what is safe to write."""
