"""What belongs to an account stays out of every cache, also when it is refused."""

import re
from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from server.api.deps import admit_hevy_call, admit_transaction
from server.api.errors import CodedError
from server.api.routes.programs import MAX_BODY_BYTES
from server.config.settings import REPOSITORY_ROOT
from server.tests.accounts import add_account, add_token
from server.tests.test_contract_check import OPERATIONS

# They answer alike to everybody, or, as the last one, with nothing.
FOR_ANY_CACHE = {"read_health", "list_programs", "preview_program", "delete_account"}
NOT_SERVED = (REPOSITORY_ROOT / "server" / "not_implemented_yet.txt").read_text().splitlines()
REFUSALS = [
    (name, status)
    for name, (_, _, operation) in OPERATIONS.items()
    if name not in FOR_ANY_CACHE and name not in NOT_SERVED
    for status in sorted(set(re.findall(r"\b([45]\d\d)\s+`", operation["description"])))
]


@pytest.fixture
def signed_in(sessions: sessionmaker[Session]) -> Iterator[dict[str, str]]:
    with sessions.begin() as session:
        token = add_token(session, add_account(session), "user")
    yield {"authorization": f"Bearer {token}"}


@pytest.mark.parametrize(("name", "status"), REFUSALS)
def test_no_refusal_the_contract_names_is_kept_by_a_cache(
    app: FastAPI, client: TestClient, signed_in: dict[str, str], name: str, status: str
) -> None:
    method, path, _ = OPERATIONS[name]
    headers, sent, params = signed_in, {}, {}

    def refuse() -> None:
        raise CodedError(int(status), "Refused by the test.", "made_up")

    if status == "401":
        headers = {}
    elif status == "413":
        sent = {"more": "x" * MAX_BODY_BYTES}
    elif status == "422":
        params = {"limit": 0}
    else:
        # What refuses with it does not matter to the header, so one refusal stands for all.
        app.dependency_overrides |= {admit_transaction: refuse, admit_hevy_call: refuse}
    address = re.sub(r"\{\w+\}", "1", path)
    answer = client.request(method, address, headers=headers, json=sent, params=params)
    assert answer.status_code == int(status)
    assert answer.headers.get_list("cache-control") == ["no-store"]
