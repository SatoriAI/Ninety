"""Reading from the Hevy API with a user's access token. Nothing here changes anything in Hevy."""

import json
import re
from collections.abc import Callable
from decimal import Decimal
from enum import Enum
from typing import Annotated, Protocol
from urllib.parse import urlencode

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    SecretStr,
    ValidationError,
    ValidationInfo,
    ValidatorFunctionWrapHandler,
    WrapValidator,
)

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
WORKOUTS_PER_PAGE = 10
# Hevy says how many pages there are. Following it further than this would use up the rate limit
# that all accounts share.
MAX_PAGES = 200
# The documentation shows UUIDs. An ID becomes part of a path, so it can be nothing that means more.
PATH_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
# Hevy documents no range for any number, so what it sends is bounded only in what it costs to hold
# and to calculate with: this many digits, before and after the point.
MOST_DIGITS = 50


class NotUsable(Enum):
    """In place of what Hevy sent and no set can be judged by. Not None, which says that the set has
    no such value: a type checker makes whoever judges decide about it.

    To the engine it is a set without the value, which is not counted. An exercise that is left with
    too few sets is held, and never judged by a number we made up."""

    NOT_USABLE = "not_usable"


def as_figure(value: object) -> int | Decimal:
    """Accepts what JSON writes as a number, and nothing that only converts to one: no text, no
    `true`. Not a `float` either, because no weight may have been one."""
    if isinstance(value, bool) or not isinstance(value, int | Decimal):
        raise ValueError("Not a number")
    if isinstance(value, int):
        sane = abs(value) < 10**MOST_DIGITS
    else:
        _, digits, exponent = value.as_tuple()
        # Decided without writing it out: 1e999999999 would take all the memory there is.
        sane = (
            len(digits) <= MOST_DIGITS
            and int(exponent) >= -MOST_DIGITS
            and value.adjusted() < MOST_DIGITS
        )
    if not sane:
        raise ValueError("Too many digits")
    return value


def as_folder_id(value: object) -> str:
    """The one form in which an ID of a folder is kept and compared: its plain digits, however Hevy
    wrote the number. Never cut or rounded, which would make it the ID of another folder."""
    figure = as_figure(value)
    if figure < 0 or figure != int(figure):
        raise ValueError("Not an ID")
    return str(int(figure))


def usable(value: object, most: int) -> int | Decimal | NotUsable:
    """The number if a set can be judged by it. Nothing in a workout fails the read for its value:
    it can be in an exercise that Ninety does not track."""
    try:
        figure = as_figure(value)
    except ValueError:
        return NotUsable.NOT_USABLE
    return figure if 0 <= figure <= most else NotUsable.NOT_USABLE


def usable_weight(value: object) -> Decimal | NotUsable | None:
    if value is None:
        return None
    figure = usable(value, most=10_000)
    # `copy_abs`, because a weight is written without a sign and Hevy can send -0.0.
    return figure if isinstance(figure, NotUsable) else Decimal(figure).copy_abs()


def usable_reps(value: object) -> int | NotUsable | None:
    if value is None:
        return None
    figure = usable(value, most=10_000)
    if isinstance(figure, NotUsable) or figure != int(figure):
        return NotUsable.NOT_USABLE
    return int(figure)


def usable_index(value: object) -> int | NotUsable | None:
    """Without a range: an index only says what comes first."""
    if value is None:
        return None
    try:
        figure = as_figure(value)
    except ValueError:
        return NotUsable.NOT_USABLE
    return int(figure) if figure == int(figure) else NotUsable.NOT_USABLE


def usable_type(value: object) -> str | NotUsable:
    return value if isinstance(value, str) else NotUsable.NOT_USABLE


def count_of_pages(value: object) -> int:
    figure = as_figure(value)
    if not 0 <= figure <= 10_000_000 or figure != int(figure):
        raise ValueError("Not a count")
    return int(figure)


def read_figure(value: object, info: ValidationInfo) -> int | Decimal:
    return as_figure(stored_figure(value, info))


def read_folder_id(value: object, info: ValidationInfo) -> str:
    return as_folder_id(stored_figure(value, info))


def stored_figure(value: object, info: ValidationInfo) -> object:
    """What Ninety stored of an answer has its decimals as text, which JSON can hold exactly. An
    answer of Hevy with text for a number stays refused."""
    return Decimal(value) if info.context is STORED and isinstance(value, str) else value


STORED = object()
# As Hevy sent it: an `int` where it wrote one.
Figure = Annotated[int | Decimal, BeforeValidator(read_figure)]
FolderId = Annotated[str, BeforeValidator(read_folder_id)]
Weight = Annotated[Decimal | NotUsable | None, BeforeValidator(usable_weight)]
Reps = Annotated[int | NotUsable | None, BeforeValidator(usable_reps)]
Index = Annotated[int | NotUsable | None, BeforeValidator(usable_index)]
SetType = Annotated[str | NotUsable, BeforeValidator(usable_type)]
Count = Annotated[int, BeforeValidator(count_of_pages)]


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
    index: Figure
    title: str
    created_at: AwareDatetime
    updated_at: AwareDatetime


class RepRange(HevyRecord):
    start: Figure | None = None
    end: Figure | None = None


class PinnedNote(HevyRecord):
    content: str


class RoutineSet(HevyRecord):
    index: Figure
    type: str
    weight_kg: Figure | None = None
    reps: Figure | None = None
    rep_range: RepRange | None = None
    distance_meters: Figure | None = None
    duration_seconds: Figure | None = None
    custom_metric: Figure | None = None


class RoutineExercise(HevyRecord):
    index: Figure
    title: str
    exercise_template_id: Identifier
    superset_id: Figure | None = None
    rest_seconds: Figure | None = None
    pinned_notes: tuple[PinnedNote, ...] = ()
    sets: tuple[RoutineSet, ...]


class Routine(HevyRecord):
    """Everything the documentation lists, as Hevy sent it, because the copy made before the first
    write needs it. Without the deprecated `notes`, which repeats `pinned_notes`."""

    id: Identifier
    title: str
    folder_id: FolderId | None = None
    created_at: AwareDatetime
    updated_at: AwareDatetime
    exercises: tuple[RoutineExercise, ...]

    @classmethod
    def from_stored(cls, dumped: object) -> "Routine":
        """From what `model_dump(mode="json")` made of it."""
        return cls.model_validate(dumped, context=STORED)


class Placed(HevyRecord):
    index: Index = None


def in_order[Item: Placed](items: tuple[Item, ...]) -> tuple[Item, ...]:
    """By `index`, which is what Hevy documents as the order. As they arrived when that does not
    give one place to each."""
    places = {item.index: item for item in items if isinstance(item.index, int)}
    if len(places) < len(items):
        return items
    return tuple(places[index] for index in sorted(places))


class WorkoutSet(Placed):
    # Judging counts the types it knows, so one that is not usable is not counted.
    type: SetType = NotUsable.NOT_USABLE
    weight_kg: Weight = None
    reps: Reps = None


class WorkoutExercise(Placed):
    exercise_template_id: Identifier
    sets: Annotated[tuple[WorkoutSet, ...], AfterValidator(in_order)]


class Workout(HevyRecord):
    """Only what judging a workout takes. Its title, notes and pictures are none of our business.

    Exercises and sets are in the order of the workout, because that is how they are judged."""

    id: Identifier
    routine_id: Identifier | None = None
    start_time: AwareDatetime
    exercises: Annotated[tuple[WorkoutExercise, ...], AfterValidator(in_order)]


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


def readable(value: object, read: ValidatorFunctionWrapHandler) -> Workout | NotUsable:
    """One workout of a list that has another shape says nothing about the others."""
    try:
        workout: Workout = read(value)
    except ValidationError:
        return NotUsable.NOT_USABLE
    return workout


class WorkoutPage(Page[Workout | NotUsable]):
    items: tuple[Annotated[Workout | NotUsable, WrapValidator(readable)], ...] = Field(
        alias="workouts"
    )


class HevyApi(Protocol):
    """Every method raises only `HevyError` and `HevyUnavailable`, and neither carries a value.
    `HevyAccessRefused` means the access token."""

    def exercise_templates(self, access: SecretStr) -> list[ExerciseTemplate]: ...

    def routine_folders(self, access: SecretStr) -> list[RoutineFolder]: ...

    def routine_folder(self, access: SecretStr, folder_id: str) -> RoutineFolder | None:
        """None when it is gone."""
        ...

    def routines(self, access: SecretStr) -> list[Routine]: ...

    def workout(self, access: SecretStr, workout_id: str) -> Workout | None:
        """None when there is no such workout, for one that its user has deleted since."""
        ...

    def newest_workouts(self, access: SecretStr) -> list[Workout]:
        """The first page of the list, 10 at most, without those in a shape we cannot use."""
        ...


class HevyApiClient:
    def exercise_templates(self, access: SecretStr) -> list[ExerciseTemplate]:
        return read_pages(TemplatePage, access, "/v1/exercise_templates", TEMPLATES_PER_PAGE)

    def routine_folders(self, access: SecretStr) -> list[RoutineFolder]:
        return read_pages(FolderPage, access, "/v1/routine_folders", FOLDERS_PER_PAGE)

    def routine_folder(self, access: SecretStr, folder_id: str) -> RoutineFolder | None:
        status, body = get(access, f"/v1/routine_folders/{folder_id}")
        if status == 404:
            return None
        return read_answer(exactly(RoutineFolder), "routine folder", status, body)

    def routines(self, access: SecretStr) -> list[Routine]:
        return read_pages(RoutinePage, access, "/v1/routines", ROUTINES_PER_PAGE)

    def workout(self, access: SecretStr, workout_id: str) -> Workout | None:
        if PATH_ID.fullmatch(workout_id) is None:
            raise HevyError("This cannot be the ID of a workout")
        status, body = get(access, f"/v1/workouts/{workout_id}")
        return None if status == 404 else read_answer(exactly(Workout), "workout", status, body)

    def newest_workouts(self, access: SecretStr) -> list[Workout]:
        query = urlencode({"page": 1, "pageSize": WORKOUTS_PER_PAGE})
        status, body = get(access, f"/v1/workouts?{query}")
        page = read_answer(exactly(WorkoutPage), "workouts", status, body)
        return [one for one in page.items if isinstance(one, Workout)]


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
            json.loads(
                body, parse_float=as_decimal, parse_int=as_integer, parse_constant=refuse_constant
            )
        )

    return parse


def as_decimal(written: str) -> Decimal | str:
    """The text itself where it is no number we could hold. A field for a number refuses it, and
    a field that Ninety does not read can say what it likes."""
    try:
        return Decimal(written)
    except ArithmeticError:
        return written


def as_integer(written: str) -> int | str:
    try:
        return int(written)
    except ValueError:  # Python converts no more than 4,300 digits.
        return written


def refuse_constant(name: str) -> None:
    raise ValueError(f"{name} is not JSON")


def get(access: SecretStr, path: str) -> tuple[int, bytes]:
    headers = {"Authorization": f"Bearer {access.get_secret_value()}"}
    status, body = send("GET", HOST, path, headers, max_answer_bytes=MAX_ANSWER_BYTES)
    if status == 401:
        raise HevyAccessRefused("Hevy refused an access token with 401")
    return status, body
