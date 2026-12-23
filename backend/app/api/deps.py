"""Shared FastAPI dependencies.

Routes receive settings, the signed-in user, a database session and the dataset
storage through these. The app keeps them in app.state, so tests can build an app
with their own settings, an in-memory database and a temporary folder.
"""

from typing import Annotated

from fastapi import Depends, Header, Request
from sqlalchemy.orm import Session

from app.core.auth import CurrentUser, user_from_header
from app.core.config import Settings
from app.db.session import get_db
from app.services.storage import DatasetStorage


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


SettingsDep = Annotated[Settings, Depends(get_app_settings)]


def get_current_user(
    settings: SettingsDep, authorization: Annotated[str | None, Header()] = None
) -> CurrentUser:
    return user_from_header(authorization, settings)


def get_storage(request: Request) -> DatasetStorage:
    return request.app.state.storage


UserDep = Annotated[CurrentUser, Depends(get_current_user)]
DbDep = Annotated[Session, Depends(get_db)]
StorageDep = Annotated[DatasetStorage, Depends(get_storage)]
