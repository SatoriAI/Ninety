"""The API of this checkout in local mode, serving the web build, for the browser tests.

Usage: serve_app.py PORT BUILD. Prints `ready`, and stops when its standard input is closed, which
also happens when the run that started it is killed.
"""

import os
import socket
import sys
from threading import Thread

import uvicorn
from alembic import command
from alembic.config import Config
from sqlalchemy import make_url

from movable_hevy import MovableHevy, controls
from server.api.app import create_app
from server.config.settings import REPOSITORY_ROOT, Settings
from server.domain.hevy_routines.opening import door_to_the_stand_in
from server.tests.conftest import ALEMBIC_INI, database_name, empty_database
from stored_requests import router as stored_requests


def main(port: int, build: str) -> None:
    # First, because a second run on this port must stop before it touches the database of the first.
    listening = socket.create_server(("127.0.0.1", port))
    os.environ["ENVIRONMENT"] = "local"
    development = make_url(Settings().database_url.get_secret_value())
    # Nothing else comes from `.env`: with a client ID in it, the tests would sign in with Hevy.
    Settings.model_config["env_file"] = None
    for setting in Settings.model_fields:
        os.environ.pop(setting.upper(), None)

    with empty_database(development, database_name(f"ninety_app_{port}", REPOSITORY_ROOT)) as url:
        os.environ |= {
            "ENVIRONMENT": "local",
            "DATABASE_URL": url.render_as_string(hide_password=False),
            "PUBLIC_URL": f"http://127.0.0.1:{port}",
            "WEB_APP_DIRECTORY": build,
            # Each test names an address of its own, so that none spends the rate limit of another.
            "BEHIND_PROXY": "true",
        }
        command.upgrade(Config(ALEMBIC_INI), "head")
        app = create_app()
        hevy = MovableHevy()
        app.state.hevy_door = door_to_the_stand_in(app.state.hevy, app.state.sealer, hevy)
        app.include_router(controls(hevy))
        app.include_router(stored_requests)
        server = uvicorn.Server(
            uvicorn.Config(app, log_level="warning", access_log=False, proxy_headers=False)
        )

        def stop_with_the_run() -> None:
            sys.stdin.read()
            server.should_exit = True

        Thread(target=stop_with_the_run, daemon=True).start()
        print("ready", flush=True)
        server.run(sockets=[listening])


main(int(sys.argv[1]), sys.argv[2])
