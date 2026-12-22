from fastapi import FastAPI

from firebreak.api import alerts, health, webhooks
from firebreak.log import configure_logging


def create_app() -> FastAPI:
    configure_logging()
    app = FastAPI(title="Firebreak")
    app.include_router(health.router)
    app.include_router(alerts.router)
    app.include_router(webhooks.router)
    return app


app = create_app()
