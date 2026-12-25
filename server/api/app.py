from base64 import b64decode
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from starlette.routing import Route

from server.api.admission import CONNECTIONS
from server.api.client_documents import ClientDocuments
from server.api.errors import install_error_handlers
from server.api.rate_limit import RateLimiter
from server.api.response_headers import GuardedApi
from server.api.routes import (
    account,
    assistants,
    changes,
    health,
    hevy_stub,
    mcp,
    oauth,
    program,
    programs,
    proposals,
    session,
    webhooks,
    workouts,
)
from server.api.routes import settings as account_settings
from server.api.schemas.errors import ErrorBody
from server.api.web_app import WebApp
from server.config.settings import Settings
from server.domain.accounts.sealing import TokenSealer
from server.domain.database import session_factory
from server.domain.hevy_routines.opening import HevyDoor, door_to_hevy, door_to_the_stand_in
from server.hevy.local_stub import LocalHevy
from server.hevy.oauth import HevyOAuth, HevyOAuthClient
from server.hevy.oauth_stub import HevyOAuthStub
from server.mcp.tools import assistant_tools


def hevy_for(settings: Settings) -> HevyOAuth:
    if settings.hevy_client_id is None or settings.hevy_client_secret is None:
        # Only a local run gets here: `Settings` requires both everywhere else.
        return HevyOAuthStub(f"{settings.public_url}{hevy_stub.CONSENT_PATH}")
    return HevyOAuthClient(
        settings.hevy_client_id,
        settings.hevy_client_secret,
        redirect_uri=f"{settings.public_url}{session.CALLBACK_PATH}",
    )


def hevy_door_for(oauth: HevyOAuth, sealer: TokenSealer) -> HevyDoor:
    if isinstance(oauth, HevyOAuthStub):
        return door_to_the_stand_in(oauth, sealer, LocalHevy())
    return door_to_hevy(oauth, sealer)


def create_app() -> FastAPI:
    settings = Settings()  # A missing secret stops the process here, before it accepts a request.
    tools = assistant_tools()
    # One answer of JSON for each request and nothing kept between two, so any process answers.
    tools.streamable_http_app(
        json_response=True,
        stateless_http=True,
        transport_security=mcp.transport_security(settings),
        max_request_body_size=mcp.MAX_BODY_BYTES,
    )

    @asynccontextmanager
    async def running_tools(_: FastAPI) -> AsyncIterator[None]:
        # The SDK runs each request in a task group, which lives as long as the service does.
        async with tools.session_manager.run():
            yield

    app = GuardedApi(
        lifespan=running_tools,
        title="Ninety API",
        version="1",
        generate_unique_id_function=lambda route: route.name,
        # The contract is the documentation. These pages are a convenience for a local run.
        openapi_url="/openapi.json" if settings.environment == "local" else None,
        # A `default` response also keeps FastAPI's own 422 schema out of the contract.
        responses={"default": {"model": ErrorBody, "description": "Any error"}},
    )
    app.state.settings = settings
    app.state.sessions = session_factory(settings, CONNECTIONS)
    app.state.hevy = hevy_for(settings)
    app.state.sealer = TokenSealer(b64decode(settings.token_encryption_key.get_secret_value()))
    app.state.hevy_door = hevy_door_for(app.state.hevy, app.state.sealer)
    app.state.rate_limiter = RateLimiter()
    app.state.client_documents = ClientDocuments()
    install_error_handlers(app)
    app.include_router(health.router)
    app.include_router(session.router)
    app.include_router(account.router)
    app.include_router(assistants.router)
    app.include_router(programs.router)
    app.include_router(account_settings.router)
    app.include_router(program.router)
    app.include_router(proposals.router)
    app.include_router(workouts.router)
    app.include_router(changes.router)
    app.include_router(webhooks.router)
    app.include_router(oauth.router)
    app.include_router(oauth.slashed)
    app.include_router(mcp.router)
    # Routes of the API's own router, and not a mount, which would answer in the web app's place.
    endpoint = mcp.McpEndpoint(tools.session_manager.handle_request, settings)
    app.router.routes.append(Route(mcp.MCP_PATH, endpoint=endpoint))
    if isinstance(app.state.hevy, HevyOAuthStub):
        app.include_router(hevy_stub.router)
    if settings.web_app_directory is not None:
        # The router's fallback and not a mount at "/", which would take over its 405 answers.
        app.router.default = WebApp(directory=settings.web_app_directory)
    return app
