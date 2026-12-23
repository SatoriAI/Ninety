from fastapi import FastAPI

from server.api.errors import install_error_handlers
from server.api.routes import health, webhooks
from server.api.schemas.errors import ErrorBody
from server.api.web_app import WebApp
from server.config.settings import Settings
from server.domain.database import session_factory


def create_app() -> FastAPI:
    settings = Settings()  # A missing secret stops the process here, before it accepts a request.
    app = FastAPI(
        title="Ninety API",
        version="1",
        generate_unique_id_function=lambda route: route.name,
        # A `default` response also keeps FastAPI's own 422 schema out of the contract.
        responses={"default": {"model": ErrorBody, "description": "Any error"}},
    )
    app.state.settings = settings
    app.state.sessions = session_factory(settings)
    install_error_handlers(app)
    app.include_router(health.router)
    app.include_router(webhooks.router)
    if settings.web_app_directory is not None:
        # The router's fallback and not a mount at "/", which would take over its 405 answers.
        app.router.default = WebApp(directory=settings.web_app_directory)
    return app
