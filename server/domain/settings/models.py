from sqlalchemy import ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from server.domain.accounts.models import OwnedByAccount
from server.domain.base import Base


class AccountSettings(OwnedByAccount, Base):
    """The switches of an account that has changed them. One without a row has them all off."""

    __tablename__ = "account_settings"

    account_id: Mapped[int] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True
    )
    automatic: Mapped[bool]
    mcp_writes: Mapped[bool]
    paused: Mapped[bool]
