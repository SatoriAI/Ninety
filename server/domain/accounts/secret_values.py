"""The random values we hand out. Only their digests are stored."""

import secrets
from hashlib import sha256


def new_secret() -> str:
    return secrets.token_urlsafe(32)


def digest(secret: str) -> bytes:
    # A plain hash is enough for 256 random bits: there is nothing to guess from a dictionary.
    return sha256(secret.encode()).digest()
