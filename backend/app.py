"""FastAPI entry point. Feature routers will be registered when implemented."""

from config import get_settings
from fastapi import FastAPI
from routers.health import router as health_router


def create_app() -> FastAPI:
    get_settings()  # Fail startup on invalid settings; never create database tables here.
    application = FastAPI(title="HishabAI", version="0.1.0")
    application.include_router(health_router)
    return application


app = create_app()
