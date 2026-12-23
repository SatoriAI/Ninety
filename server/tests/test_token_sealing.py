from dataclasses import replace

import pytest
from cryptography.exceptions import InvalidTag
from pydantic import SecretStr

from server.domain.accounts.sealing import TokenSealer
from server.hevy.oauth import HevyTokens

TOKENS = HevyTokens(SecretStr("fake-access"), SecretStr("fake-refresh"))
SEALER = TokenSealer(b"a" * 32)


def test_sealed_tokens_open_with_the_same_key_for_the_same_user() -> None:
    assert SEALER.open(SEALER.seal(TOKENS, "user-1"), "user-1") == TOKENS


def test_sealed_tokens_say_nothing_about_the_tokens() -> None:
    first, second = SEALER.seal(TOKENS, "user-1"), SEALER.seal(TOKENS, "user-1")
    assert b"fake" not in first.ciphertext
    # A fresh nonce each time. With a repeated one the two would be equal.
    assert first.ciphertext != second.ciphertext


def test_another_key_does_not_open_them_and_has_another_id() -> None:
    other = TokenSealer(b"b" * 32)
    sealed = SEALER.seal(TOKENS, "user-1")
    assert other.seal(TOKENS, "user-1").key_id != sealed.key_id
    with pytest.raises(InvalidTag):
        other.open(sealed, "user-1")


def test_tokens_copied_to_another_user_do_not_open() -> None:
    with pytest.raises(InvalidTag):
        SEALER.open(SEALER.seal(TOKENS, "user-1"), "user-2")


def test_changed_tokens_do_not_open() -> None:
    sealed = SEALER.seal(TOKENS, "user-1")
    changed = sealed.ciphertext[:-1] + bytes([sealed.ciphertext[-1] ^ 1])
    with pytest.raises(InvalidTag):
        SEALER.open(replace(sealed, ciphertext=changed), "user-1")


def test_a_shorter_key_is_refused() -> None:
    # 16 bytes would be accepted by the cipher, as a weaker one.
    with pytest.raises(ValueError, match="32 bytes"):
        TokenSealer(b"a" * 16)
