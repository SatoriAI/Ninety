from collections.abc import Iterable
from datetime import datetime, timedelta

from sqlalchemy import delete
from sqlalchemy.orm import Session

from server.domain.webhooks.models import WebhookRecording
from server.hevy.webhooks import SIGNATURE_HEADER, parse_delivery

RETENTION = timedelta(days=14)
CREDENTIAL_HEADERS = ("authorization", "proxy-authorization", "cookie", SIGNATURE_HEADER)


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
            headers=[
                [name, value] for name, value in headers if name.lower() not in CREDENTIAL_HEADERS
            ],
            signature_valid=signature_valid,
            hevy_workout_id=delivery and delivery.workout_id,
            hevy_user_id=delivery and delivery.user_id,
        )
    )


def delete_expired_recordings(session: Session, now: datetime) -> None:
    session.execute(delete(WebhookRecording).where(WebhookRecording.received_at < now - RETENTION))
