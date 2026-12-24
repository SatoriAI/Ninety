from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier

import pytest
from pydantic import SecretStr
from sqlalchemy.orm import Session, sessionmaker

from server.domain.accounts.asking_hevy import ask_hevy
from server.domain.accounts.hevy_access import NotConnected
from server.hevy.api import ExerciseTemplate
from server.hevy.api_stub import HevyApiStub
from server.hevy.errors import HevyAccessRefused, HevyError, HevyUnavailable
from server.tests.test_hevy_access import (
    REFUSED,
    SEALER,
    UNAVAILABLE,
    ScriptedHevy,
    access,
    row,
    sign_in,
    stored_refresh_token,
)

NOW = datetime.now(UTC)
HOUR = timedelta(hours=1)
MINUTE = timedelta(minutes=1)
SECOND = timedelta(seconds=1)


class Question:
    """Refuses each token on its list and answers with any other."""

    def __init__(self, *refused: str, meanwhile: Callable[[], object] = lambda: None) -> None:
        self.asked: list[str] = []
        self._refused = refused
        self._meanwhile = meanwhile

    def __call__(self, access: SecretStr) -> str:
        self.asked.append(access.get_secret_value())
        if self.asked[-1] in self._refused:
            self._meanwhile()
            raise HevyAccessRefused("status 401")
        return self.asked[-1]


@pytest.fixture
def account_id(sessions: sessionmaker[Session]) -> int:
    """An account whose access token was given half an hour ago."""
    return sign_in(sessions, "old", NOW + HOUR / 2)


def test_a_question_is_asked_with_a_refreshed_token_when_the_old_one_has_expired(
    sessions: sessionmaker[Session],
) -> None:
    account_id = sign_in(sessions, "old", NOW)
    given = ask_hevy(sessions, ScriptedHevy(), SEALER, account_id, NOW, Question())
    assert given == "marker-access-refreshed-1"


def test_a_method_of_the_client_is_a_question(
    sessions: sessionmaker[Session], account_id: int
) -> None:
    squat = ExerciseTemplate(id="squat", title="Squat", type="weight_reps", is_custom=False)
    hevy = HevyApiStub(templates=[squat])
    question = hevy.exercise_templates
    assert ask_hevy(sessions, ScriptedHevy(), SEALER, account_id, NOW, question) == [squat]


def test_a_refused_access_token_is_replaced_and_the_question_asked_once_more(
    sessions: sessionmaker[Session], account_id: int, caplog: pytest.LogCaptureFixture
) -> None:
    question = Question("marker-access-old")
    given = ask_hevy(sessions, ScriptedHevy(), SEALER, account_id, NOW, question)
    assert given == "marker-access-refreshed-1"
    assert "status 401" in caplog.text
    assert "marker" not in caplog.text


def test_a_refusal_of_a_new_access_token_disconnects_nobody_and_is_an_error(
    sessions: sessionmaker[Session], account_id: int
) -> None:
    question = Question("marker-access-old", "marker-access-refreshed-1")
    with pytest.raises(HevyError, match="401") as failure:
        ask_hevy(sessions, ScriptedHevy(), SEALER, account_id, NOW, question)
    assert type(failure.value) is HevyError
    assert failure.value.__context__ is None
    assert question.asked == ["marker-access-old", "marker-access-refreshed-1"]
    assert stored_refresh_token(sessions) == "marker-refresh-refreshed-1"


@pytest.mark.parametrize(("age", "refreshes"), [(5 * MINUTE - SECOND, 0), (5 * MINUTE, 1)])
def test_no_refresh_token_is_spent_when_hevy_refuses_a_token_it_gave_under_5_minutes_ago(
    sessions: sessionmaker[Session], age: timedelta, refreshes: int
) -> None:
    account_id = sign_in(sessions, "old", NOW + HOUR - age)
    before = row(sessions)
    hevy = ScriptedHevy()
    question = Question("marker-access-old", "marker-access-refreshed-1")
    for _ in range(3):
        with pytest.raises(HevyError, match="moments ago" if refreshes == 0 else "Hevy refused"):
            ask_hevy(sessions, hevy, SEALER, account_id, NOW, question)
    # Also the token that replaced the old one is not replaced again.
    assert len(hevy.sent) == refreshes
    assert (row(sessions) == before) == (refreshes == 0)


def test_only_a_refused_refresh_token_disconnects(
    sessions: sessionmaker[Session], account_id: int
) -> None:
    before = row(sessions)
    question = Question("marker-access-old")
    with pytest.raises(HevyUnavailable):
        ask_hevy(sessions, ScriptedHevy(UNAVAILABLE), SEALER, account_id, NOW, question)
    assert row(sessions) == before
    with pytest.raises(NotConnected):
        ask_hevy(sessions, ScriptedHevy(REFUSED), SEALER, account_id, NOW, question)


@pytest.mark.parametrize("failure", [HevyError("status 403"), HevyUnavailable("status 503")])
def test_any_other_failure_of_a_question_is_passed_on_without_a_refresh(
    sessions: sessionmaker[Session], account_id: int, failure: Exception
) -> None:
    before = row(sessions)
    hevy = ScriptedHevy()

    def fail(_: SecretStr) -> str:
        raise failure

    with pytest.raises(type(failure), match="status"):
        ask_hevy(sessions, hevy, SEALER, account_id, NOW, fail)
    assert row(sessions) == before
    assert hevy.sent == []


def test_a_token_that_was_replaced_while_hevy_refused_the_old_one_is_not_refreshed_again(
    sessions: sessionmaker[Session], account_id: int
) -> None:
    hevy = ScriptedHevy()
    # Another caller, for whom the old token has expired.
    refresh = Question(
        "marker-access-old", meanwhile=lambda: access(sessions, hevy, account_id, NOW + HOUR)
    )
    assert ask_hevy(sessions, hevy, SEALER, account_id, NOW, refresh) == "marker-access-refreshed-1"
    assert hevy.sent == ["marker-refresh-old"]
    again = Question(
        "marker-access-refreshed-1", meanwhile=lambda: sign_in(sessions, "new", NOW + HOUR)
    )
    assert ask_hevy(sessions, hevy, SEALER, account_id, NOW, again) == "marker-access-new"
    assert hevy.sent == ["marker-refresh-old"]


def test_a_refused_token_that_a_sign_in_has_just_replaced_gives_way_to_the_new_one(
    sessions: sessionmaker[Session], account_id: int
) -> None:
    hevy = ScriptedHevy()
    question = Question("marker-access-old", meanwhile=lambda: sign_in(sessions, "new", NOW + HOUR))
    assert ask_hevy(sessions, hevy, SEALER, account_id, NOW, question) == "marker-access-new"
    assert hevy.sent == []


def test_of_two_callers_with_the_same_refused_token_one_refreshes(
    sessions: sessionmaker[Session], account_id: int
) -> None:
    hevy = ScriptedHevy()
    with ThreadPoolExecutor(2) as threads:
        both_refused = Barrier(2)
        questions = [Question("marker-access-old", meanwhile=both_refused.wait) for _ in "ab"]
        asked = [
            threads.submit(ask_hevy, sessions, hevy, SEALER, account_id, NOW, question)
            for question in questions
        ]
        given = [answer.result(10) for answer in asked]
    assert given == ["marker-access-refreshed-1"] * 2
    assert hevy.sent == ["marker-refresh-old"]
