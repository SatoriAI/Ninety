"""The JSON form of what the engine takes and returns, described in the README.

Decoding refuses what does not have the shape of its type. Whether a decoded state is valid
for its program is a question for `validate_state`, and preferences for `validate_prefs`."""

from dataclasses import fields, is_dataclass
from datetime import datetime
from decimal import Decimal
from enum import Enum
from types import NoneType, UnionType
from typing import Union, get_args, get_origin, get_type_hints

from ninety_engine.plans import Advance, Replan, RoutinePlan
from ninety_engine.prefs import UserPrefs
from ninety_engine.state import ProgramState, WorkoutResult
from ninety_engine.validating import _type_problems

# No float: the format has no number that is not whole.
type JsonValue = bool | int | str | list[JsonValue] | dict[str, JsonValue] | None
type Encodable = ProgramState | UserPrefs | RoutinePlan | Advance | Replan | WorkoutResult


def to_json(value: Encodable) -> JsonValue:
    """Plain data for `json.dumps`. Raises `ValueError` for a value that `from_json` would
    refuse, so that nothing is stored that cannot be read back."""
    data = _encoded(value)
    from_json(type(value), data)
    return data


def from_json[T: Encodable](kind: type[T], data: object) -> T:
    """The value `to_json` wrote, from what `json.loads` returned.

    Raises `ValueError` with the path of the first field that is wrong, items of an array
    counted from 1: `ProgramState.tracks.1.week is int, not str`. A valid state for its
    program is more than this: see `validate_state`."""
    value = _decoded(kind, data, kind.__name__)
    assert isinstance(value, kind)
    return value


def _encoded(value: object) -> JsonValue:
    match value:
        case None | bool() | int() | str():
            return value
        case Enum():
            return _encoded(value.value)
        case Decimal():
            return _digits(value)
        case datetime():
            return value.isoformat()
        case tuple():
            return [_encoded(item) for item in value]
    if not is_dataclass(value):
        raise ValueError(f"{type(value).__name__} has no JSON form")
    return {field.name: _encoded(getattr(value, field.name)) for field in fields(value)}


def _digits(amount: Decimal) -> str:
    """Plain digits: no exponent and no trailing zeros."""
    text = f"{amount:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def _decoded(hint: object, data: object, where: str) -> object:
    """Builds what an annotation asks for, through its constructor. The parts are checked
    before the whole, so a constructor only ever sees the types it is annotated with."""
    if get_origin(hint) in (Union, UnionType):
        # The types here have no union but "or None".
        (option,) = (option for option in get_args(hint) if option is not NoneType)
        return None if data is None else _decoded(option, data, where)
    if get_origin(hint) is tuple:
        items = enumerate(_checked(list, data, where), start=1)
        return tuple(_decoded(get_args(hint)[0], item, f"{where}.{n}") for n, item in items)
    if hint is Decimal:
        # Left as text for `Weight`, which would also take an integer.
        return _checked(str, data, where)
    if hint is datetime:
        return _moment(_checked(str, data, where), where)
    if isinstance(hint, type) and issubclass(hint, Enum):
        for member in hint:
            if member.value == data:
                return member
        raise ValueError(f"{where} is one of {', '.join(member.value for member in hint)}")
    if isinstance(hint, type) and is_dataclass(hint):
        return _built(hint, _checked(dict, data, where), where)
    _refuse_another_type(hint, data, where)
    return data


def _built(kind: type, data: dict[str, object], where: str) -> object:
    hints = get_type_hints(kind)
    for name in data:
        if name not in hints:
            raise ValueError(f"{where}.{name} is not a field of {kind.__name__}")
    for name in hints:
        if name not in data:
            raise ValueError(f"{where}.{name} is missing")
    parts = {name: _decoded(hint, data[name], f"{where}.{name}") for name, hint in hints.items()}
    try:
        return kind(**parts)
    except ValueError as error:
        raise ValueError(f"{where}: {error}") from error


def _moment(text: str, where: str) -> datetime:
    try:
        moment = datetime.fromisoformat(text)
    except ValueError as error:
        raise ValueError(f"{where} is an ISO 8601 date and time") from error
    if moment.utcoffset() is None:
        raise ValueError(f"{where} needs its offset")
    return moment


def _checked[T](kind: type[T], data: object, where: str) -> T:
    _refuse_another_type(kind, data, where)
    assert isinstance(data, kind)
    return data


def _refuse_another_type(hint: object, data: object, where: str) -> None:
    for problem in _type_problems(data, hint, where):
        raise ValueError(f"{problem.where} {problem.message}")
