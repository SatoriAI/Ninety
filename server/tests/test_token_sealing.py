from base64 import b64encode, urlsafe_b64decode
from dataclasses import replace

import pytest
from pydantic import SecretStr

from server.domain.accounts.sealing import DamagedTokens, SealedWithAnotherKey, TokenSealer
from server.domain.accounts.secret_values import new_secret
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
    with pytest.raises(SealedWithAnotherKey):
        other.open(sealed, "user-1")


def test_tokens_copied_to_another_user_do_not_open() -> None:
    with pytest.raises(DamagedTokens):
        SEALER.open(SEALER.seal(TOKENS, "user-1"), "user-2")


def test_changed_tokens_do_not_open() -> None:
    sealed = SEALER.seal(TOKENS, "user-1")
    changed = sealed.ciphertext[:-1] + bytes([sealed.ciphertext[-1] ^ 1])
    with pytest.raises(DamagedTokens):
        SEALER.open(replace(sealed, ciphertext=changed), "user-1")


@pytest.mark.parametrize("length", [0, 7, 11, 12, 27, 40])
def test_tokens_cut_short_do_not_open(length: int) -> None:
    sealed = SEALER.seal(TOKENS, "user-1")
    with pytest.raises(DamagedTokens):
        SEALER.open(replace(sealed, ciphertext=sealed.ciphertext[:length]), "user-1")


def test_the_error_about_another_key_quotes_nothing_from_the_row() -> None:
    sealed = replace(SEALER.seal(TOKENS, "user-1"), key_id="marker\nforged line")
    with pytest.raises(SealedWithAnotherKey) as refusal:
        SEALER.open(sealed, "user-1")
    assert "marker" not in f"{refusal.value!r}"


def test_the_id_of_a_key_gives_no_part_of_the_key_away() -> None:
    key = bytes(range(100, 132))
    key_id = TokenSealer(key).seal(TOKENS, "user-1").key_id
    # Too short to hold the key in any spelling, and not a piece of it either.
    assert len(key_id) == 16
    for spelled in (key.hex(), b64encode(key).decode(), key.decode("latin-1")):
        assert key_id not in spelled


def test_a_secret_value_has_256_random_bits() -> None:
    first, second = new_secret(), new_secret()
    assert first != second
    assert len(urlsafe_b64decode(first + "=")) == 32


def test_a_shorter_key_is_refused() -> None:
    # 16 bytes would be accepted by the cipher, as a weaker one.
    with pytest.raises(ValueError, match="32 bytes"):
        TokenSealer(b"a" * 16)
