import ast
import copy
import runpy
import shutil
from http import HTTPStatus
from pathlib import Path
from typing import Any

import pytest
import yaml
from fastapi import FastAPI
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from server.api.deps import admit_hevy_call, admit_transaction
from server.api.rate_limit import limit_rate
from server.api.routes.programs import MAX_BODY_BYTES
from server.config.settings import REPOSITORY_ROOT
from server.contract_check import NOT_IMPLEMENTED_YET, problems, read_list


def operation(name: str, schema: str = "Thing") -> dict[str, Any]:
    answer = {"schema": {"$ref": f"#/components/schemas/{schema}"}}
    return {
        "operationId": name,
        "responses": {"200": {"content": {"application/json": answer}}},
    }


def schema_of(operations: dict[str, dict[str, Any]], **schemas: dict[str, Any]) -> dict[str, Any]:
    return {
        "openapi": "3.1.0",
        "info": {"title": "An API", "version": "1"},
        "paths": copy.deepcopy(operations),
        "components": {"schemas": {"Thing": {"type": "object"}} | schemas},
    }


SERVED = {"/things": {"get": operation("list_things")}}
TO_COME = {"/things/{id}": {"get": operation("read_thing", "Detail")}}
DETAIL = {"type": "object", "required": ["id"]}


CONTRACT = yaml.safe_load((REPOSITORY_ROOT / "server" / "openapi.yaml").read_text())
OPERATIONS = {
    operation["operationId"]: (method, path, operation)
    for path, item in CONTRACT["paths"].items()
    for method, operation in item.items()
}


# An operation the app does not serve yet answers nothing. The task that serves it removes its
# line from the list, and that alone brings it under the test below.
SERVED_WITH_A_BODY = [
    name
    for name, (*_, one) in OPERATIONS.items()
    if "requestBody" in one and name not in read_list(NOT_IMPLEMENTED_YET)
]


@pytest.mark.parametrize("name", SERVED_WITH_A_BODY)
def test_the_contract_says_which_operations_refuse_a_long_body(
    client: TestClient, name: str
) -> None:
    method, path, operation = OPERATIONS[name]
    answer = client.request(method, path, json={"more": "x" * MAX_BODY_BYTES})
    refused = (answer.status_code, answer.json()["codes"]) == (413, ["content_too_large"])
    assert refused == ("413 `content_too_large`" in " ".join(operation["description"].split()))


def test_the_contract_says_which_operations_have_a_limit_of_requests(app: FastAPI) -> None:
    def calls(dependant: Dependant) -> set[object]:
        return {dependant.call}.union(*map(calls, dependant.dependencies))

    limited = {
        route.name
        for route in app.routes
        if isinstance(route, APIRoute)
        and calls(route.dependant) & {admit_transaction, admit_hevy_call, limit_rate}
    }
    served = OPERATIONS.keys() & {route.name for route in app.routes if isinstance(route, APIRoute)}
    for name in served:
        said = "429 `rate_limited`" in " ".join(OPERATIONS[name][2]["description"].split())
        assert said == (name in limited), name


def test_the_contract_requires_what_a_verdict_and_a_routine_always_have() -> None:
    schemas = CONTRACT["components"]["schemas"]
    for name in ("Verdict", "RoutineChange"):
        assert set(schemas[name]["required"]) == schemas[name]["properties"].keys()


def test_an_app_that_serves_the_contract_passes() -> None:
    assert problems(schema_of(SERVED), schema_of(SERVED), []) == []


def test_a_served_operation_that_differs_from_the_contract_fails() -> None:
    served = schema_of(SERVED)
    served["paths"]["/things"]["get"]["responses"]["204"] = {"description": "Nothing"}

    found = problems(schema_of(SERVED), served, [])

    assert "+          description: Nothing" in found


def test_a_served_schema_that_differs_from_the_contract_fails() -> None:
    served = schema_of(SERVED, Thing={"type": "string"})

    assert "+      type: string" in problems(schema_of(SERVED), served, [])


def test_an_operation_the_app_does_not_serve_yet_passes_while_it_is_listed() -> None:
    contract = schema_of(SERVED | TO_COME, Detail=DETAIL)

    assert problems(contract, schema_of(SERVED), ["read_thing"]) == []


def test_an_operation_the_app_does_not_serve_fails_when_it_is_not_listed() -> None:
    contract = schema_of(SERVED | TO_COME, Detail=DETAIL)

    assert "-      operationId: read_thing" in problems(contract, schema_of(SERVED), [])


def test_a_listed_operation_that_the_app_serves_fails() -> None:
    whole = schema_of(SERVED | TO_COME, Detail=DETAIL)

    found = problems(whole, whole, ["read_thing"])

    assert found[0].startswith("read_thing is listed as not implemented yet, but the app serves")


def test_a_listed_operation_that_the_contract_does_not_have_fails() -> None:
    found = problems(schema_of(SERVED), schema_of(SERVED), ["read_thing"])

    assert found == [
        "read_thing is listed as not implemented yet, but the contract has no such operation."
    ]


def test_a_served_operation_missing_from_the_contract_fails() -> None:
    served = schema_of(SERVED | TO_COME, Detail=DETAIL)

    assert "+      operationId: read_thing" in problems(schema_of(SERVED), served, [])


def test_the_titles_pydantic_adds_are_not_compared_but_a_property_called_title_is() -> None:
    contract = schema_of(SERVED, Thing={"type": "object", "properties": {"title": {}}})
    titled = {"type": "object", "title": "Thing", "properties": {"title": {"title": "Title"}}}
    without_the_property = {"type": "object", "properties": {}}

    assert problems(contract, schema_of(SERVED, Thing=titled), []) == []
    assert problems(contract, schema_of(SERVED, Thing=without_the_property), []) != []


def test_every_code_the_error_handlers_name_is_a_deliberate_code_of_the_contract() -> None:
    # Reaches the literals in `server/api/errors.py` and the two statuses it names by their
    # HTTP name. A domain exception mapped there keeps its code a literal, or extends this.
    contract = yaml.safe_load((REPOSITORY_ROOT / "server" / "openapi.yaml").read_text())
    deliberate = set(contract["components"]["schemas"]["ErrorCode"]["enum"])
    handlers = ast.parse((REPOSITORY_ROOT / "server" / "api" / "errors.py").read_text())
    named = {
        call.args[2].value
        for call in ast.walk(handlers)
        if isinstance(call, ast.Call)
        and getattr(call.func, "id", None) == "error_response"
        and len(call.args) > 2
        and isinstance(call.args[2], ast.Constant)
    } | {HTTPStatus(status).name.lower() for status in (401, 404)}

    # Nobody receives the answer to a caller who hung up, so no client can branch on it.
    assert named - {"client_disconnected"} <= deliberate
    assert {"invalid_request", "internal_error"} <= named


def run_a_copy(directory: Path, contract: dict[str, Any], listed: str) -> int | str | None:
    # The script reads the contract and the list beside itself, so a copy runs whole.
    script = shutil.copy(REPOSITORY_ROOT / "server" / "contract_check.py", directory)
    (directory / "openapi.yaml").write_text(yaml.safe_dump(contract))
    (directory / "not_implemented_yet.txt").write_text(listed)
    with pytest.raises(SystemExit) as stopped:
        runpy.run_path(str(script), run_name="__main__")
    return stopped.value.code


def test_the_script_fails_with_a_diff_and_leaves_the_contract_and_the_list_alone(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    contract = yaml.safe_load((REPOSITORY_ROOT / "server" / "openapi.yaml").read_text())
    contract["info"]["title"] = "Another API"
    listed = (REPOSITORY_ROOT / "server" / "not_implemented_yet.txt").read_text()

    assert run_a_copy(tmp_path, contract, listed) == 1

    printed = capsys.readouterr().out.splitlines()
    assert "-  title: Another API" in printed
    assert "+  title: Ninety API" in printed
    assert yaml.safe_load((tmp_path / "openapi.yaml").read_text()) == contract
    assert (tmp_path / "not_implemented_yet.txt").read_text() == listed


def test_the_script_reads_the_list_past_its_comments(tmp_path: Path) -> None:
    contract = yaml.safe_load((REPOSITORY_ROOT / "server" / "openapi.yaml").read_text())
    contract["paths"] |= TO_COME
    contract["components"]["schemas"]["Detail"] = DETAIL
    listed = (REPOSITORY_ROOT / "server" / "not_implemented_yet.txt").read_text()

    assert run_a_copy(tmp_path, contract, f"{listed}# Still to come.\nread_thing  # soon\n") == 0
