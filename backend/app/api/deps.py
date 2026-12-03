"""Shared FastAPI dependencies.

Routes receive settings through `SettingsDep` instead of calling get_settings()
directly. The app stores its settings in app.state, so tests can create an app with
their own settings (e.g. a tiny upload limit) without touching backend/.env.
"""

from typing import Annotated

from fastapi import Depends, Request

from app.core.config import Settings


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


SettingsDep = Annotated[Settings, Depends(get_app_settings)]
