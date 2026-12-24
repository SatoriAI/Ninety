"""Reading from the Hevy API with a user's access token. Nothing here changes anything in Hevy."""

from decimal import Decimal
from typing import Protocol
from urllib.parse import quote, urlencode

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, SecretStr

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
    id: int
    index: int
    title: str
    created_at: AwareDatetime
    updated_at: AwareDatetime


class RepRange(HevyRecord):
    start: int | None = None
    end: int | None = None


class PinnedNote(HevyRecord):
    content: str


class RoutineSet(HevyRecord):
    index: int
    type: str
    weight_kg: Decimal | None = None
    reps: int | None = None
    rep_range: RepRange | None = None
    distance_meters: Decimal | None = None
    duration_seconds: Decimal | None = None
    custom_metric: Decimal | None = None


class RoutineExercise(HevyRecord):
    index: int
    title: str
    exercise_template_id: Identifier
    superset_id: int | None = None
    rest_seconds: int | None = None
    pinned_notes: tuple[PinnedNote, ...] = ()
    sets: tuple[RoutineSet, ...]


class Routine(HevyRecord):
    """Everything the documentation lists, because the copy made before the first write needs it.
    Without the deprecated `notes`, which repeats `pinned_notes`."""

    id: Identifier
    title: str
    folder_id: int | None = None
    created_at: AwareDatetime
    updated_at: AwareDatetime
    exercises: tuple[RoutineExercise, ...]


class WorkoutSet(HevyRecord):
    index: int
    type: str
    weight_kg: Decimal | None = None
    reps: int | None = None


class WorkoutExercise(HevyRecord):
    index: int
    exercise_template_id: Identifier
    sets: tuple[WorkoutSet, ...]


class Workout(HevyRecord):
    """Only what judging a workout takes. Its title, notes and pictures are none of our business."""

    id: Identifier
    routine_id: Identifier | None = None
    start_time: AwareDatetime
    exercises: tuple[WorkoutExercise, ...]


class Page[Item](HevyRecord):
    page_count: int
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
        status, body = get(access, f"/v1/workouts/{quote(workout_id, safe='')}")
        return None if status == 404 else read_answer(Workout, "workout", status, body)


def read_pages[Item](
    shape: type[Page[Item]], access: SecretStr, path: str, page_size: int
) -> list[Item]:
    items: list[Item] = []
    for page in range(1, MAX_PAGES + 1):
        status, body = get(access, f"{path}?{urlencode({'page': page, 'pageSize': page_size})}")
        answer = read_answer(shape, path, status, body)
        items += answer.items
        if page >= answer.page_count:
            return items
    # Part of a list is never returned as the whole of it.
    raise HevyError(f"The {path} endpoint has more than {MAX_PAGES} pages")


def get(access: SecretStr, path: str) -> tuple[int, bytes]:
    headers = {"Authorization": f"Bearer {access.get_secret_value()}"}
    status, body = send("GET", HOST, path, headers, max_answer_bytes=MAX_ANSWER_BYTES)
    if status == 401:
        raise HevyAccessRefused("Hevy refused an access token with 401")
    return status, body
