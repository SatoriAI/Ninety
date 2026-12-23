"""Hold the running app to `server/openapi.yaml`. Never writes the contract or the list.

The contract is written ahead of the server. Every operation the app serves must equal the
contract's, and an operation the app does not serve yet must be named in
`server/not_implemented_yet.txt`. That list is exactly the contract minus the app, so it can
only shrink: an entry the app serves fails, and so does an entry the contract does not have."""

import difflib
import sys
from pathlib import Path
from typing import Any

import yaml

from server.api.app import create_app

CONTRACT = Path(__file__).with_name("openapi.yaml")
NOT_IMPLEMENTED_YET = Path(__file__).with_name("not_implemented_yet.txt")
METHODS = {"get", "put", "post", "delete", "patch", "options", "head", "trace"}

type Schema = dict[str, Any]


def as_lines(schema: Schema) -> list[str]:
    return yaml.safe_dump(schema, sort_keys=True).splitlines()


def without_titles(node: Any) -> Any:
    """Pydantic names every model and field in a `title`, which no client reads; the contract
    leaves them out. A property called `title` is a schema, not a string, and stays."""
    if isinstance(node, dict):
        return {
            key: without_titles(value)
            for key, value in node.items()
            if not (key == "title" and isinstance(value, str))
        }
    if isinstance(node, list):
        return [without_titles(value) for value in node]
    return node


def comparable(schema: Schema) -> Schema:
    return schema | {part: without_titles(schema.get(part, {})) for part in ("paths", "components")}


def operations(schema: Schema) -> dict[str, tuple[str, str]]:
    return {
        operation["operationId"]: (path, method)
        for path, item in schema["paths"].items()
        for method, operation in item.items()
        if method in METHODS
    }


def expected_of(contract: Schema, served: Schema, to_come: set[str]) -> Schema:
    """The contract as the app must serve it today: without the listed operations, and without
    the components only they reach, which FastAPI does not emit before a route uses them."""
    paths = {
        path: {
            method: operation
            for method, operation in item.items()
            if method not in METHODS or operation["operationId"] not in to_come
        }
        for path, item in contract["paths"].items()
    }
    components = {
        section: {name: entry for name, entry in entries.items() if name in theirs}
        for section, entries in contract["components"].items()
        if (theirs := served["components"].get(section))
    }
    return contract | {
        "paths": {path: item for path, item in paths.items() if item},
        "components": components,
    }


def problems(contract: Schema, served: Schema, listed: list[str]) -> list[str]:
    contract, served = comparable(contract), comparable(served)
    ours, theirs = operations(contract), operations(served)
    found = [
        f"{name} is listed as not implemented yet, but the contract has no such operation."
        for name in listed
        if name not in ours
    ]
    found += [
        f"{name} is listed as not implemented yet, but the app serves it: remove it from the list."
        for name in listed
        if name in ours and ours[name] in theirs.values()
    ]
    expected = expected_of(contract, served, set(listed))
    if expected != served:
        diff = difflib.unified_diff(
            as_lines(expected), as_lines(served), "server/openapi.yaml", "the app", lineterm=""
        )
        found += [
            "The app does not serve the contract. A `-` line is in the contract and not in "
            "the app: implement it, or list its operation as not implemented yet. A `+` line "
            "is served and not in the contract.",
            *diff,
        ]
    return found


def read_list(path: Path) -> list[str]:
    lines = (line.split("#")[0].strip() for line in path.read_text().splitlines())
    return [line for line in lines if line]


def main() -> int:
    contract = yaml.safe_load(CONTRACT.read_text())
    found = problems(contract, create_app().openapi(), read_list(NOT_IMPLEMENTED_YET))
    print(*found, sep="\n", end="\n" if found else "")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
