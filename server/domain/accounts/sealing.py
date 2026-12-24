"""Encryption of Hevy tokens before they are stored."""

import json
import os
from dataclasses import dataclass
from hashlib import sha256

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import SecretStr

from server.hevy.oauth import HevyTokens

KEY_BYTES = 32
NONCE_BYTES = 12


@dataclass(frozen=True)
class SealedTokens:
    # Which key opens them, so that a second key can be introduced beside this one.
    key_id: str
    ciphertext: bytes


class SealedWithAnotherKey(Exception):
    """These tokens need a key this process does not have."""


class DamagedTokens(Exception):
    """The ciphertext was changed, cut short, or belongs to another user."""


class TokenSealer:
    """AES-256-GCM. The Hevy user ID is authenticated with the tokens, so a ciphertext copied to
    the row of another user does not open."""

    def __init__(self, key: bytes) -> None:
        if len(key) != KEY_BYTES:
            raise ValueError(f"The token encryption key must be {KEY_BYTES} bytes long")
        self._cipher = AESGCM(key)
        self._key_id = sha256(b"ninety token key" + key).hexdigest()[:16]

    def seal(self, tokens: HevyTokens, hevy_user_id: str) -> SealedTokens:
        plain = json.dumps([tokens.access.get_secret_value(), tokens.refresh.get_secret_value()])
        nonce = os.urandom(NONCE_BYTES)
        sealed = self._cipher.encrypt(nonce, plain.encode(), hevy_user_id.encode())
        return SealedTokens(self._key_id, nonce + sealed)

    def open(self, sealed: SealedTokens, hevy_user_id: str) -> HevyTokens:
        """Raises `SealedWithAnotherKey` or `DamagedTokens`.

        Neither is a reason to delete anything: whoever can write the row chooses which one comes,
        and a deployment with the wrong key gets the first for every account."""
        if sealed.key_id != self._key_id:
            # The row's own identifier stays out: no value from a row reaches a log.
            raise SealedWithAnotherKey(f"Sealed with a key other than {self._key_id}")
        nonce, body = sealed.ciphertext[:NONCE_BYTES], sealed.ciphertext[NONCE_BYTES:]
        try:
            plain = self._cipher.decrypt(nonce, body, hevy_user_id.encode())
        except (InvalidTag, ValueError):  # The second for a nonce that was cut short.
            raise DamagedTokens from None
        access, refresh = json.loads(plain)
        return HevyTokens(SecretStr(access), SecretStr(refresh))
