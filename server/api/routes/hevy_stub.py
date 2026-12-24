"""Hevy's consent page for a local run without Hevy. Not part of the contract."""

from html import escape
from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse

from server.api.deps import HevyDep, SettingsDep
from server.api.routes.session import CALLBACK_PATH
from server.hevy.oauth_stub import HevyOAuthStub

CONSENT_PATH = "/stub/hevy/consent"


def read_stub(settings: SettingsDep, hevy: HevyDep) -> HevyOAuthStub:
    """Checked at each request too, because these pages sign anybody in without asking Hevy."""
    if settings.environment != "local" or not isinstance(hevy, HevyOAuthStub):
        raise HTTPException(404)
    return hevy


StubDep = Annotated[HevyOAuthStub, Depends(read_stub)]
router = APIRouter(include_in_schema=False)


@router.get(CONSENT_PATH)
def show_consent(_: StubDep, state: str) -> HTMLResponse:
    denied = f"{CALLBACK_PATH}?{urlencode({'error': 'access_denied', 'state': state})}"
    approve = f"{CONSENT_PATH}/approve?{urlencode({'state': state})}"
    return HTMLResponse(
        "<!doctype html><title>Stand-in for Hevy</title><h1>Stand-in for Hevy</h1>"
        f'<p><a href="{escape(approve)}">Approve</a></p><p><a href="{escape(denied)}">Deny</a></p>'
    )


@router.get(f"{CONSENT_PATH}/approve")
def approve(stub: StubDep, state: str, user: str = "stub-user") -> RedirectResponse:
    query = urlencode({"code": stub.approve(user), "state": state})
    return RedirectResponse(f"{CALLBACK_PATH}?{query}", status_code=303)
