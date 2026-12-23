from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request

from server.api.deps import SessionDep, SettingsDep
from server.domain.webhooks.recording import record_webhook
from server.hevy.webhooks import SIGNATURE_HEADER, signature_is_valid

# A documented delivery is under 200 bytes. This leaves room for it to grow, and bounds what a
# stranger can make us read and keep.
MAX_BODY_BYTES = 16 * 1024

router = APIRouter()


async def read_limited_body(request: Request) -> bytes:
    body = bytearray()
    # Counted as it arrives: `Content-Length` can be absent.
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BODY_BYTES:
            raise HTTPException(413, "The request body is too large.")
    return bytes(body)


# Not part of the client contract. Hevy counts only the status 200 as delivered.
@router.post("/webhooks/hevy", include_in_schema=False)
def receive_hevy_webhook(
    request: Request,
    body: Annotated[bytes, Depends(read_limited_body)],
    settings: SettingsDep,
    session: SessionDep,
) -> dict[str, str]:
    signature_valid = None
    if settings.hevy_client_secret is not None:
        signature = request.headers.get(SIGNATURE_HEADER)
        signature_valid = signature_is_valid(body, signature, settings.hevy_client_secret)
        if not signature_valid:
            raise HTTPException(401, "The signature is missing or wrong.")
    record_webhook(session, body, request.headers.items(), signature_valid)
    return {}
