from fastapi import FastAPI

from server.api.errors import install_error_handlers
from server.api.routes import health
from server.api.schemas.errors import ErrorBody
from server.config.settings import Settings


def create_app() -> FastAPI:
    Settings()  # A missing secret stops the process here, before it accepts a request.
    app = FastAPI(
        title="Ninety API",
        version="1",
        generate_unique_id_function=lambda route: route.name,
        # A `default` response also keeps FastAPI's own 422 schema out of the contract.
        responses={"default": {"model": ErrorBody, "description": "Any error"}},
    )
    install_error_handlers(app)
    app.include_router(health.router)
    return app
