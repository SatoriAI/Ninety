from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Identity, LargeBinary, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from server.domain.base import Base


class WebhookRecording(Base):
    """One webhook request as it arrived. Two deliveries of one workout are two rows."""

    __tablename__ = "webhook_recordings"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    body: Mapped[bytes] = mapped_column(LargeBinary)
    # Name and value pairs, because a header can repeat.
    headers: Mapped[list[list[str]]] = mapped_column(JSONB)
    # Null when there was no secret to check the signature with.
    signature_valid: Mapped[bool | None]
    # Both null when the body is not a delivery in the shape Hevy documents.
    hevy_workout_id: Mapped[str | None]
    hevy_user_id: Mapped[str | None]
