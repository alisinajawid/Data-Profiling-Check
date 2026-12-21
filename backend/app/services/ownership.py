"""Every lookup of a user's data goes through here (A1).

Each query joins up to the workspace and requires workspace.owner_id == the signed-in
user. Another user's id gives the same 404 as an id that does not exist, so nobody
can find out which ids exist by guessing.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import CurrentUser
from app.core.errors import AppError, ErrorCode
from app.db.models import Analysis, Dataset, Workspace

DEFAULT_WORKSPACE_NAME = "My workspace"


def not_found(what: str) -> AppError:
    return AppError(ErrorCode.NOT_FOUND, f"{what} was not found.")


def list_workspaces(db: Session, user: CurrentUser) -> list[Workspace]:
    query = select(Workspace).where(Workspace.owner_id == user.id).order_by(Workspace.created_at)
    return list(db.scalars(query))


def default_workspace(db: Session, user: CurrentUser) -> Workspace:
    """The user's first workspace, created on first use."""
    workspaces = list_workspaces(db, user)
    if workspaces:
        return workspaces[0]
    workspace = Workspace(owner_id=user.id, name=DEFAULT_WORKSPACE_NAME)
    db.add(workspace)
    db.commit()
    return workspace


def owned_workspace(db: Session, user: CurrentUser, workspace_id: uuid.UUID) -> Workspace:
    workspace = db.scalar(
        select(Workspace).where(Workspace.id == workspace_id, Workspace.owner_id == user.id)
    )
    if workspace is None:
        raise not_found("The workspace")
    return workspace


def owned_dataset(db: Session, user: CurrentUser, dataset_id: uuid.UUID) -> Dataset:
    dataset = db.scalar(
        select(Dataset)
        .join(Workspace)
        .where(Dataset.id == dataset_id, Workspace.owner_id == user.id)
    )
    if dataset is None:
        raise not_found("The dataset")
    return dataset


def owned_analysis(db: Session, user: CurrentUser, analysis_id: uuid.UUID) -> Analysis:
    analysis = db.scalar(
        select(Analysis)
        .join(Dataset)
        .join(Workspace)
        .where(Analysis.id == analysis_id, Workspace.owner_id == user.id)
    )
    if analysis is None:
        raise not_found("The analysis")
    return analysis
