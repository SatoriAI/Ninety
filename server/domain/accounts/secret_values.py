"""The random values we hand out. Only their digests are stored."""

import secrets
from hashlib import sha256


def new_secret() -> str:
    return secrets.token_urlsafe(32)


def as_bytes(value: str) -> bytes:
    """For a value a stranger sent. JSON can spell half of a surrogate pair, which is a wrong value
    like any other, and a plain `encode` raises for it."""
    return value.encode("utf-8", "surrogatepass")


def digest(secret: str) -> bytes:
    # A plain hash is enough for 256 random bits: there is nothing to guess from a dictionary.
    return sha256(as_bytes(secret)).digest()
