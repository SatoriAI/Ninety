from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Event

import pytest
from pydantic import SecretStr
from sqlalchemy.orm import Session, sessionmaker

from server.domain.accounts.asking_hevy import ask_hevy
from server.domain.accounts.hevy_access import NotConnected, usable_access_token
from server.hevy.api import ExerciseTemplate
from server.hevy.api_stub import HevyApiStub
from server.hevy.errors import HevyAccessRefused, HevyError, HevyUnavailable
from server.tests.test_hevy_access import (
    SEALER,
    ScriptedHevy,
    row,
    sign_in,
    stored_refresh_token,
    wait_until,
    waiting,
)

NOW = datetime.now(UTC)
HOUR = timedelta(hours=1)


def refuse(_: SecretStr) -> str:
    raise HevyAccessRefused("status 401")


def test_a_question_is_asked_with_the_refreshed_token(sessions: sessionmaker[Session]) -> None:
    account_id = sign_in(sessions, "old", NOW)
    used = ask_hevy(sessions, ScriptedHevy(), SEALER, account_id, NOW, lambda access: access)
    assert used.get_secret_value() == "marker-access-refreshed-1"


def test_a_method_of_the_client_is_a_question(sessions: sessionmaker[Session]) -> None:
    account_id = sign_in(sessions, "old", NOW + HOUR)
    squat = ExerciseTemplate(id="squat", title="Squat", type="weight_reps", is_custom=False)
    hevy = HevyApiStub(templates=[squat])
    asked = ask_hevy(sessions, ScriptedHevy(), SEALER, account_id, NOW, hevy.exercise_templates)
    assert asked == [squat]


def test_a_refused_access_token_marks_the_connection_lost(
    sessions: sessionmaker[Session],
) -> None:
    account_id = sign_in(sessions, "old", NOW + HOUR)
    hevy = ScriptedHevy()
    with pytest.raises(NotConnected):
        ask_hevy(sessions, hevy, SEALER, account_id, NOW, refuse)
    assert NOW in row(sessions)
    assert hevy.sent == []


@pytest.mark.parametrize("failure", [HevyError("status 403"), HevyUnavailable("status 503")])
def test_any_other_failure_of_a_question_leaves_the_connection_as_it_is(
    sessions: sessionmaker[Session], failure: Exception
) -> None:
    account_id = sign_in(sessions, "old", NOW + HOUR)
    before = row(sessions)

    def fail(_: SecretStr) -> str:
        raise failure

    with pytest.raises(type(failure), match="status"):
        ask_hevy(sessions, ScriptedHevy(), SEALER, account_id, NOW, fail)
    assert row(sessions) == before


def test_a_refusal_of_a_token_that_a_sign_in_replaced_says_nothing_about_the_new_one(
    sessions: sessionmaker[Session],
) -> None:
    account_id = sign_in(sessions, "old", NOW + HOUR)

    def refuse_after_a_sign_in(access: SecretStr) -> str:
        sign_in(sessions, "new", NOW + HOUR)
        return refuse(access)

    with pytest.raises(HevyUnavailable, match="replaced"):
        ask_hevy(sessions, ScriptedHevy(), SEALER, account_id, NOW, refuse_after_a_sign_in)
    assert stored_refresh_token(sessions) == "marker-refresh-new"


def test_a_refusal_during_a_refresh_does_not_cost_the_refreshed_tokens(
    sessions: sessionmaker[Session],
) -> None:
    """Whether a refresh ends the old access token at once is not documented. If it does, whoever
    is still using that token is refused before the new ones are stored."""
    account_id = sign_in(sessions, "old", NOW + HOUR)
    refreshing = Event()

    def answer_once_somebody_waits() -> None:
        refreshing.set()
        wait_until(sessions, waiting("advisory"), 1)

    def refuse_during_a_refresh(access: SecretStr) -> str:
        hevy = ScriptedHevy(meanwhile=answer_once_somebody_waits)
        other.submit(usable_access_token, sessions, hevy, SEALER, account_id, NOW + HOUR)
        assert refreshing.wait(10)
        return refuse(access)

    with ThreadPoolExecutor(1) as other, pytest.raises(HevyUnavailable, match="replaced"):
        ask_hevy(sessions, ScriptedHevy(), SEALER, account_id, NOW, refuse_during_a_refresh)
    assert stored_refresh_token(sessions) == "marker-refresh-refreshed-1"
