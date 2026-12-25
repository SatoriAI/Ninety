from fastapi import APIRouter

from server.api.deps import SessionFactoryDep, UserCaller
from server.domain.accounts.removing import delete_account as delete_everything

router = APIRouter(tags=["account"])


@router.delete("/api/v1/account", status_code=204)
def delete_account(caller: UserCaller, sessions: SessionFactoryDep) -> None:
    """Disconnect Hevy and delete the account. The two are one act, because Ninety has
    nothing to keep without Hevy: it removes everything stored about the user, which is the
    Hevy tokens and user ID, the program, the proposals, the change log, the workout
    records, recorded webhook requests, every session and every push token. It cannot be
    undone. The same removal runs by itself 30 days after Hevy access is lost.

    Hevy: no call. The routines already written stay in the user's Hevy account.
    Errors: 401 `unauthorized`, 403 `assistant_not_allowed`, 429 `rate_limited`."""
    delete_everything(sessions, caller.account_id)
