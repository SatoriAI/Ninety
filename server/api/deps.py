from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session, sessionmaker

from server.config.settings import Settings


def read_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def open_session(request: Request) -> Iterator[Session]:
    """One transaction for one request: committed when the route returns, undone when it raises."""
    sessions: sessionmaker[Session] = request.app.state.sessions
    with sessions.begin() as session:
        yield session


SettingsDep = Annotated[Settings, Depends(read_settings)]
# For a plain `def` route: these calls block, and an `async` one would hold up every other request.
# It is closed once the route returns, so a background task or a stream opens a session of its own.
# `function` commits before the response is sent. The default commits after it, so a failed
# commit would already have been answered as a success.
SessionDep = Annotated[Session, Depends(open_session, scope="function")]
