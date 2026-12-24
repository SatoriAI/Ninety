from sqlalchemy.orm import Session


def judge_waiting_workouts(session: Session, account_id: int) -> None:
    """Where the workouts that wait to be judged are judged, before a manual change or a change of
    unit is applied (section 8.7 of docs/RULES-531.md). Called with the account locked.

    Nothing records a workout yet, so none can wait."""
