from collections.abc import Iterable
from datetime import datetime, timedelta

from sqlalchemy import delete
from sqlalchemy.orm import Session

from server.domain.webhooks.models import WebhookRecording
from server.hevy.webhooks import parse_delivery

RETENTION = timedelta(days=14)
# What a replay and debugging need, in the lower case ASGI delivers. Anything else is dropped, so
# a credential in a header nobody thought of is never stored.
RECORDED_HEADERS = (
    "content-type",
    "content-length",
    "user-agent",
    "forwarded",
    "x-forwarded-for",
    "x-forwarded-host",
    "x-forwarded-proto",
    "x-real-ip",
    "x-request-id",
    "x-railway-request-id",
)


def record_webhook(
    session: Session,
    body: bytes,
    headers: Iterable[tuple[str, str]],
    signature_valid: bool | None,
) -> None:
    delivery = parse_delivery(body)
    session.add(
        WebhookRecording(
            body=body,
            headers=[[name, value] for name, value in headers if name in RECORDED_HEADERS],
            signature_valid=signature_valid,
            hevy_workout_id=delivery and delivery.workout_id,
            hevy_user_id=delivery and delivery.user_id,
        )
    )


def delete_expired_recordings(session: Session, now: datetime) -> None:
    session.execute(delete(WebhookRecording).where(WebhookRecording.received_at < now - RETENTION))
