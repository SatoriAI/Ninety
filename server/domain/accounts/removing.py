from sqlalchemy import delete
from sqlalchemy.orm import Session

from server.domain.accounts.models import Account, SignIn
from server.domain.webhooks.models import WebhookRecording


def remove_account(session: Session, hevy_user_id: str) -> None:
    """Delete everything stored about a user. Tables that reference the account go with it.

    A sign-in and a recording exist without an account, so they are found by the Hevy user ID. The
    sign-ins go first: one being finished right now creates the account, and waiting for it here
    means that the account is there to be deleted."""
    session.execute(delete(SignIn).where(SignIn.hevy_user_id == hevy_user_id))
    session.execute(delete(WebhookRecording).where(WebhookRecording.hevy_user_id == hevy_user_id))
    session.execute(delete(Account).where(Account.hevy_user_id == hevy_user_id))
