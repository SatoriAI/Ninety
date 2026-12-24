from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy.orm import Session, sessionmaker

from server.domain.accounts.sealing import TokenSealer
from server.domain.hevy_routines.connected import HevyAccount
from server.domain.hevy_routines.gate import WriteGate, gate_to_hevy
from server.hevy.api import HevyApi, HevyApiClient
from server.hevy.local_stub import LocalHevy
from server.hevy.oauth import HevyOAuth


@dataclass(frozen=True)
class HevyDoor:
    """How this process gets to Hevy, for whichever account it acts for."""

    oauth: HevyOAuth
    sealer: TokenSealer
    reads: Callable[[int], HevyApi]
    gate_for: Callable[[HevyAccount], WriteGate]

    def account(self, sessions: sessionmaker[Session], account_id: int) -> HevyAccount:
        """For reading only. `account_id` is that of whoever is asking, never one that a request
        names."""
        return HevyAccount(account_id, sessions, self.oauth, self.sealer, self.reads(account_id))

    def gate(self, sessions: sessionmaker[Session], account_id: int) -> WriteGate:
        return self.gate_for(self.account(sessions, account_id))


def door_to_hevy(oauth: HevyOAuth, sealer: TokenSealer) -> HevyDoor:
    return HevyDoor(oauth, sealer, lambda _: HevyApiClient(), gate_to_hevy)


def door_to_the_stand_in(oauth: HevyOAuth, sealer: TokenSealer, local: LocalHevy) -> HevyDoor:
    return HevyDoor(
        oauth,
        sealer,
        reads=lambda account_id: local.side_of(account_id).account,
        gate_for=lambda account: WriteGate(account, local.side_of(account.account_id)),
    )
