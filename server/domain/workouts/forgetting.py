from datetime import datetime

from sqlalchemy import delete, exists, or_, select
from sqlalchemy.orm import Session

from server.domain.accounts.models import Account
from server.domain.programs.models import Program
from server.domain.proposals.models import Proposal
from server.domain.webhooks.models import WebhookRecording
from server.domain.webhooks.recording import RETENTION
from server.domain.workouts.models import Workout


def delete_records_of_other_workouts(session: Session, now: datetime) -> None:
    """Delete the records of workouts that were never Ninety's to judge: from no routine of Ninety,
    or from before the program. One that failed before it was ever read has no session either, and
    goes with them. They only keep a delivery from being read a second time, so one stays while a
    recording of it is left. One that a proposal names is part of the program's history."""
    announced = exists().where(
        Account.id == Workout.account_id,
        WebhookRecording.hevy_user_id == Account.hevy_user_id,
        WebhookRecording.hevy_workout_id == Workout.hevy_id,
    )
    before_the_program = exists().where(
        Program.account_id == Workout.account_id, Program.created_at > Workout.started_at
    )
    forgotten = (
        Workout.status.in_(("held", "failed")),
        or_(Workout.session.is_(None), before_the_program),
        Workout.recorded_at < now - RETENTION,
        ~announced,
        ~exists().where(Proposal.workout_id == Workout.id),
    )
    # One that somebody is judging or counting right now is left for tomorrow.
    free = select(Workout.id).where(*forgotten).with_for_update(skip_locked=True)
    ours = session.scalars(free).all()
    # Asked again now that nobody else can change them: a proposal made while the first query ran
    # is not in what that query saw. No test can stop it between the two.
    session.execute(delete(Workout).where(Workout.id.in_(ours), *forgotten))
