from collections.abc import Iterable
from datetime import datetime, timedelta

from sqlalchemy import delete, exists, select
from sqlalchemy.orm import Session

from server.domain.accounts.models import Account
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
    """Record a delivery, unless it is about somebody who has no account.

    Deleting an account does not take back what the user granted at Hevy, so Hevy can go on
    announcing the workouts of a user about whom nothing may be stored."""
    delivery = parse_delivery(body)
    if delivery is not None and not has_account(session, delivery.user_id):
        return
    session.add(
        WebhookRecording(
            body=body,
            headers=[[name, value] for name, value in headers if name in RECORDED_HEADERS],
            signature_valid=signature_valid,
            hevy_workout_id=delivery and delivery.workout_id,
            hevy_user_id=delivery and delivery.user_id,
        )
    )


def has_account(session: Session, hevy_user_id: str) -> bool:
    return session.scalar(select(exists().where(Account.hevy_user_id == hevy_user_id))) or False


def delete_expired_recordings(session: Session, now: datetime) -> None:
    session.execute(delete(WebhookRecording).where(WebhookRecording.received_at < now - RETENTION))
