"""Public, non-sensitive runtime feature flags for the web client."""

from fastapi import APIRouter
from pydantic import BaseModel

from app.core.config import settings

router = APIRouter(prefix="/api", tags=["config"])


class AppConfigResponse(BaseModel):
    demo_mode: bool


@router.get("/config", response_model=AppConfigResponse)
def app_config() -> AppConfigResponse:
    return AppConfigResponse(demo_mode=settings.demo_mode)
