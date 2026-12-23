"""Who am I, and my workspaces (A1)."""

from fastapi import APIRouter, status

from app.api.deps import DbDep, SettingsDep, UserDep
from app.db.models import Workspace
from app.schemas.workspace import MeResponse, WorkspaceCreate, WorkspaceOut
from app.services.ownership import default_workspace, list_workspaces

router = APIRouter(tags=["account"])


@router.get("/me", response_model=MeResponse)
def me(user: UserDep, db: DbDep, settings: SettingsDep) -> MeResponse:
    default_workspace(db, user)  # first visit creates "My workspace"
    return MeResponse(
        user_id=user.id,
        email=user.email,
        auth_mode=settings.auth_mode,
        workspaces=[WorkspaceOut.model_validate(w, from_attributes=True) for w in list_workspaces(db, user)],
    )


@router.get("/workspaces", response_model=list[WorkspaceOut])
def get_workspaces(user: UserDep, db: DbDep) -> list[WorkspaceOut]:
    default_workspace(db, user)
    return [WorkspaceOut.model_validate(w, from_attributes=True) for w in list_workspaces(db, user)]


@router.post("/workspaces", response_model=WorkspaceOut, status_code=status.HTTP_201_CREATED)
def create_workspace(body: WorkspaceCreate, user: UserDep, db: DbDep) -> WorkspaceOut:
    default_workspace(db, user)  # the default must exist first, so it stays the oldest
    workspace = Workspace(owner_id=user.id, name=body.name.strip())
    db.add(workspace)
    db.commit()
    return WorkspaceOut.model_validate(workspace, from_attributes=True)
