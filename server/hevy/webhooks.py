import hmac
from typing import Annotated

from pydantic import BaseModel, Field, SecretStr, StringConstraints, ValidationError

SIGNATURE_HEADER = "hevy-signature"

# Postgres text cannot hold a NUL character, which JSON can spell.
Identifier = Annotated[str, StringConstraints(pattern=r"^[^\x00]+$")]


class Delivery(BaseModel):
    workout_id: Identifier = Field(alias="workoutId")
    user_id: Identifier = Field(alias="userId")


def signature_is_valid(body: bytes, signature: str | None, client_secret: SecretStr) -> bool:
    key = client_secret.get_secret_value().encode()
    expected = f"sha256={hmac.digest(key, body, 'sha256').hex()}"
    # Constant time, so the answer does not say how much of a guess was right. No test can see
    # that. Bytes, because the comparison refuses text outside ASCII.
    return hmac.compare_digest(expected.encode(), (signature or "").encode())


def parse_delivery(body: bytes) -> Delivery | None:
    try:
        return Delivery.model_validate_json(body)
    except ValidationError:
        return None
