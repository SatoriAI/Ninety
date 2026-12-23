import copy
import runpy
import shutil
from pathlib import Path
from typing import Any

import pytest
import yaml

from server.config.settings import REPOSITORY_ROOT
from server.contract_check import problems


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
    renamed = {"type": "object", "properties": {"name": {}}}

    assert problems(contract, schema_of(SERVED, Thing=titled), []) == []
    assert problems(contract, schema_of(SERVED, Thing=renamed), []) != []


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
    contract["paths"] = {"/health": contract["paths"]["/health"]} | TO_COME
    contract["components"]["schemas"]["Detail"] = DETAIL

    assert run_a_copy(tmp_path, contract, "# Still to come.\nread_thing  # soon\n") == 0
