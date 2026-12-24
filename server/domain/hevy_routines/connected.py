from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from pydantic import SecretStr
from sqlalchemy.orm import Session, sessionmaker

from server.domain.accounts.asking_hevy import ask_hevy
from server.domain.accounts.sealing import TokenSealer
from server.hevy.api import HevyApi
from server.hevy.oauth import HevyOAuth


@dataclass(frozen=True)
class HevyAccount:
    """One account and the way to ask Hevy about it."""

    account_id: int
    sessions: sessionmaker[Session]
    oauth: HevyOAuth
    sealer: TokenSealer
    reads: HevyApi

    def ask[Answer](self, now: datetime, question: Callable[[SecretStr], Answer]) -> Answer:
        return ask_hevy(self.sessions, self.oauth, self.sealer, self.account_id, now, question)
