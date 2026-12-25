"""Everything Ninety can change in Hevy: a routine folder created, a routine created, a routine
updated. Only `server/domain/hevy_routines/gate.py` may use it."""

import json
from dataclasses import replace
from decimal import Decimal
from typing import Annotated, Protocol

from pydantic import SecretStr, StringConstraints

from server.hevy.api import HOST, PATH_ID, FolderId, HevyRecord, exactly
from server.hevy.contents import RepRangeContent, RoutineContent, SetContent
from server.hevy.errors import (
    HevyAccessRefused,
    HevyError,
    HevyGone,
    HevyRoutineLimit,
    HevyUnavailable,
)
from server.hevy.transport import RATE_LIMIT_WINDOW, read_answer, send

FOLDERS_PATH = "/v1/routine_folders"
ROUTINES_PATH = "/v1/routines"
# The answer to a write repeats one routine.
MAX_ANSWER_BYTES = 1024 * 1024


class HevyWrites(Protocol):
    """Raises `HevyError` when Hevy refused, so nothing was changed, and `HevyUnavailable` when it
    may or may not have done it. Neither carries a value."""

    def create_folder(self, access: SecretStr, title: str) -> str:
        """Return its ID."""
        ...

    def create_routine(self, access: SecretStr, content: RoutineContent) -> str:
        """Return its ID. `HevyRoutineLimit` when a free account is full."""
        ...

    def update_routine(self, access: SecretStr, routine_id: str, content: RoutineContent) -> None:
        """`HevyGone` when it is not there any more."""
        ...


class CreatedFolder(HevyRecord):
    id: FolderId


class RoutineIdentity(HevyRecord):
    id: Annotated[str, StringConstraints(pattern=rf"^(?:{PATH_ID.pattern})$")]


class CreatedRoutine(HevyRecord):
    routine: RoutineIdentity


class HevyWritesClient:
    def create_folder(self, access: SecretStr, title: str) -> str:
        body = json.dumps({"routine_folder": {"title": title}})
        answer = send(
            "POST", HOST, FOLDERS_PATH, bearer(access), body=body, max_answer_bytes=MAX_ANSWER_BYTES
        )
        return created(CreatedFolder, *answer).id

    def create_routine(self, access: SecretStr, content: RoutineContent) -> str:
        body = as_json(without_open_ranges(content))
        status, answer = send(
            "POST",
            HOST,
            ROUTINES_PATH,
            bearer(access),
            body=body,
            max_answer_bytes=MAX_ANSWER_BYTES,
        )
        if status == 403:
            raise HevyRoutineLimit("Hevy refused to create a routine with 403")
        return created(CreatedRoutine, status, answer).routine.id

    def update_routine(self, access: SecretStr, routine_id: str, content: RoutineContent) -> None:
        body = as_json(content)
        status, _ = send(
            "PUT",
            HOST,
            f"{ROUTINES_PATH}/{routine_id}",
            bearer(access),
            body=body,
            max_answer_bytes=MAX_ANSWER_BYTES,
        )
        if status == 404:
            raise HevyGone("Hevy has no such routine any more: 404")
        # What the answer says is not read: the write is done, whatever its shape.
        refuse_unless(status, 200)


def bearer(access: SecretStr) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {access.get_secret_value()}",
        "Content-Type": "application/json",
    }


def refuse_unless(status: int, done: int) -> None:
    if status == 401:
        raise HevyAccessRefused("Hevy refused an access token with 401")
    if status == 429:
        raise HevyUnavailable("Hevy answered a write with 429", wait=RATE_LIMIT_WINDOW)
    # 408 is Hevy's side of a timeout. It is no more an answer than ours is.
    if 400 <= status < 500 and status != 408:
        raise HevyError(f"Hevy refused a write with {status}")
    if status != done:
        raise HevyUnavailable(f"Hevy answered a write with {status}")


def created[Record: HevyRecord](shape: type[Record], status: int, body: bytes) -> Record:
    refuse_unless(status, 201)
    try:
        return read_answer(exactly(shape), "created", 200, body)
    except HevyError:
        pass  # Raised below, so that the error does not keep this one in it.
    raise HevyUnavailable("Hevy created something and did not say what")


def without_open_ranges(content: RoutineContent) -> RoutineContent:
    """Hevy documents a rep range with one end for an update and not for a creation. The update that
    follows each creation has it."""

    def creatable(one: SetContent) -> SetContent:
        half = one.rep_range and None in (one.rep_range.start, one.rep_range.end)
        return replace(one, rep_range=None) if half else one

    exercises = (
        replace(exercise, sets=tuple(map(creatable, exercise.sets)))
        for exercise in content.exercises
    )
    return replace(content, exercises=tuple(exercises))


def as_json(content: RoutineContent) -> str:
    """Written out, because `json` writes a number with a fraction only from a float, and no weight
    may have been one. Texts are its work, so nothing in them can end the string they are in."""
    exercises = ", ".join(
        f'{{"exercise_template_id": {json.dumps(exercise.template_id)},'
        f' "pinned_notes": {json.dumps([{"content": note} for note in exercise.notes])},'
        f' "sets": [{", ".join(map(set_as_json, exercise.sets))}]}}'
        for exercise in content.exercises
    )
    return (
        f'{{"routine": {{"title": {json.dumps(content.title)},'
        f' "folder_id": {content.folder_id}, "exercises": [{exercises}]}}}}'
    )


def set_as_json(one: SetContent) -> str:
    """Without what the set does not say, because an update replaces the whole set."""
    said = {
        "weight_kg": one.weight_kg,
        "reps": one.reps,
        "rep_range": one.rep_range,
        "distance_meters": one.distance_meters,
        "duration_seconds": one.duration_seconds,
        "custom_metric": one.custom_metric,
    }
    fields = [
        f'"{name}": {value_as_json(value)}' for name, value in said.items() if value is not None
    ]
    return f"{{{', '.join([f'"type": {json.dumps(one.type)}', *fields])}}}"


def value_as_json(value: int | Decimal | RepRangeContent) -> str:
    if isinstance(value, RepRangeContent):
        start, end = (
            "null" if one is None else value_as_json(one) for one in (value.start, value.end)
        )
        return f'{{"start": {start}, "end": {end}}}'
    text = f"{value:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text
