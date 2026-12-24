"""Reading from the Hevy API with a user's access token. Nothing here changes anything in Hevy."""

import json
import re
from collections.abc import Callable
from decimal import Decimal
from typing import Annotated, Protocol
from urllib.parse import urlencode

from pydantic import AwareDatetime, BaseModel, BeforeValidator, ConfigDict, Field, SecretStr

from server.hevy.errors import HevyAccessRefused, HevyError
from server.hevy.transport import read_answer, send
from server.hevy.webhooks import Identifier

HOST = "api.hevyapp.com"
# Ten routines of many exercises, each with notes of up to 10,000 characters, still fit.
MAX_ANSWER_BYTES = 8 * 1024 * 1024
# The largest pages the documentation allows.
TEMPLATES_PER_PAGE = 100
ROUTINES_PER_PAGE = 10
FOLDERS_PER_PAGE = 10
# Hevy says how many pages there are. Following it further than this would use up the rate limit
# that all accounts share.
MAX_PAGES = 200
# The documentation shows UUIDs. An ID becomes part of a path, so it can be nothing that means more.
WORKOUT_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
# A double, which is what a service like this computes with, prints at most 17.
MAX_SIGNIFICANT_DIGITS = 20
MOST_DECIMAL_PLACES = 30


def number(most: int, least: int = 0) -> BeforeValidator:
    """Accepts what JSON writes as a number, and nothing that only converts to one: no text, no
    `true`. Not a `float` either, because no weight may have been one."""

    def check(value: object) -> int | Decimal:
        # The range first: turning 1e999999999 into digits would take all the memory there is.
        if (
            isinstance(value, bool)
            or not isinstance(value, int | Decimal)
            or not least <= value <= most
        ):
            raise ValueError("Not a number in the range")
        if isinstance(value, Decimal):
            _, digits, exponent = value.as_tuple()
            if len(digits) > MAX_SIGNIFICANT_DIGITS or int(exponent) < -MOST_DECIMAL_PLACES:
                raise ValueError("Too many digits")
        return value

    return BeforeValidator(check)


# Bounds nobody's training reaches. They keep out what can only be a mistake.
Kilograms = Annotated[Decimal, number(10_000)]
Measure = Annotated[Decimal, number(10_000_000)]
Reps = Annotated[int, number(10_000)]
Count = Annotated[int, number(10_000_000)]
# What a database column holds. Whether the order of a folder can be negative is not documented.
FolderId = Annotated[int, number(2**63 - 1)]
FolderIndex = Annotated[int, number(2**31 - 1, least=-(2**31))]


class HevyRecord(BaseModel):
    """What we keep of an answer. Anything Hevy sends beside it is dropped here."""

    # A validation error prints what it was given, and here that is a user's training.
    model_config = ConfigDict(frozen=True, hide_input_in_errors=True)


class ExerciseTemplate(HevyRecord):
    id: Identifier
    title: str
    # `weight_reps` and others. Open sets, as far as the documentation says.
    type: str
    equipment: str | None = None
    is_custom: bool


class RoutineFolder(HevyRecord):
    id: FolderId
    index: FolderIndex
    title: str
    created_at: AwareDatetime
    updated_at: AwareDatetime


class RepRange(HevyRecord):
    start: Reps | None = None
    end: Reps | None = None


class PinnedNote(HevyRecord):
    content: str


class RoutineSet(HevyRecord):
    index: Count
    type: str
    weight_kg: Kilograms | None = None
    reps: Reps | None = None
    rep_range: RepRange | None = None
    distance_meters: Measure | None = None
    duration_seconds: Measure | None = None
    custom_metric: Measure | None = None


class RoutineExercise(HevyRecord):
    index: Count
    title: str
    exercise_template_id: Identifier
    superset_id: Count | None = None
    rest_seconds: Count | None = None
    pinned_notes: tuple[PinnedNote, ...] = ()
    sets: tuple[RoutineSet, ...]


class Routine(HevyRecord):
    """Everything the documentation lists, because the copy made before the first write needs it.
    Without the deprecated `notes`, which repeats `pinned_notes`."""

    id: Identifier
    title: str
    folder_id: FolderId | None = None
    created_at: AwareDatetime
    updated_at: AwareDatetime
    exercises: tuple[RoutineExercise, ...]


class WorkoutSet(HevyRecord):
    index: Count
    type: str
    weight_kg: Kilograms | None = None
    reps: Reps | None = None


class WorkoutExercise(HevyRecord):
    index: Count
    exercise_template_id: Identifier
    sets: tuple[WorkoutSet, ...]


class Workout(HevyRecord):
    """Only what judging a workout takes. Its title, notes and pictures are none of our business."""

    id: Identifier
    routine_id: Identifier | None = None
    start_time: AwareDatetime
    exercises: tuple[WorkoutExercise, ...]


class Page[Item](HevyRecord):
    page: Count
    page_count: Count
    items: tuple[Item, ...]


class TemplatePage(Page[ExerciseTemplate]):
    items: tuple[ExerciseTemplate, ...] = Field(alias="exercise_templates")


class FolderPage(Page[RoutineFolder]):
    items: tuple[RoutineFolder, ...] = Field(alias="routine_folders")


class RoutinePage(Page[Routine]):
    items: tuple[Routine, ...] = Field(alias="routines")


class HevyApi(Protocol):
    """Every method raises only `HevyError` and `HevyUnavailable`, and neither carries a value.
    `HevyAccessRefused` means the access token."""

    def exercise_templates(self, access: SecretStr) -> list[ExerciseTemplate]: ...

    def routine_folders(self, access: SecretStr) -> list[RoutineFolder]: ...

    def routines(self, access: SecretStr) -> list[Routine]: ...

    def workout(self, access: SecretStr, workout_id: str) -> Workout | None:
        """None when there is no such workout, for one that its user has deleted since."""
        ...


class HevyApiClient:
    def exercise_templates(self, access: SecretStr) -> list[ExerciseTemplate]:
        return read_pages(TemplatePage, access, "/v1/exercise_templates", TEMPLATES_PER_PAGE)

    def routine_folders(self, access: SecretStr) -> list[RoutineFolder]:
        return read_pages(FolderPage, access, "/v1/routine_folders", FOLDERS_PER_PAGE)

    def routines(self, access: SecretStr) -> list[Routine]:
        return read_pages(RoutinePage, access, "/v1/routines", ROUTINES_PER_PAGE)

    def workout(self, access: SecretStr, workout_id: str) -> Workout | None:
        if WORKOUT_ID.fullmatch(workout_id) is None:
            raise HevyError("This cannot be the ID of a workout")
        status, body = get(access, f"/v1/workouts/{workout_id}")
        return None if status == 404 else read_answer(exactly(Workout), "workout", status, body)


def read_pages[Item](
    shape: type[Page[Item]], access: SecretStr, path: str, page_size: int
) -> list[Item]:
    items: list[Item] = []
    for page in range(1, MAX_PAGES + 1):
        status, body = get(access, f"{path}?{urlencode({'page': page, 'pageSize': page_size})}")
        answer = read_answer(exactly(shape), path, status, body)
        if answer.page != page:
            raise HevyError(f"The {path} endpoint answered with another page than page {page}")
        items += answer.items
        if page >= answer.page_count:
            return items
    # Part of a list is never returned as the whole of it.
    raise HevyError(f"The {path} endpoint has more than {MAX_PAGES} pages")


def exactly[Record: HevyRecord](shape: type[Record]) -> Callable[[bytes], Record]:
    """Parse JSON without a float on the way, which is what the parser of pydantic makes of it."""

    def parse(body: bytes) -> Record:
        return shape.model_validate(
            json.loads(body, parse_float=Decimal, parse_constant=refuse_constant)
        )

    return parse


def refuse_constant(name: str) -> None:
    raise ValueError(f"{name} is not JSON")


def get(access: SecretStr, path: str) -> tuple[int, bytes]:
    headers = {"Authorization": f"Bearer {access.get_secret_value()}"}
    status, body = send("GET", HOST, path, headers, max_answer_bytes=MAX_ANSWER_BYTES)
    if status == 401:
        raise HevyAccessRefused("Hevy refused an access token with 401")
    return status, body
