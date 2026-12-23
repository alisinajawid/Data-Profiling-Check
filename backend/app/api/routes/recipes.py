"""Recipes (A8): save a dataset's applied steps under a name; replay them elsewhere.

There is no "run recipe" endpoint: the client sends the recipe's steps to /preview and
/apply, so a replay is checked and approved like any other change.
"""

import uuid

from fastapi import APIRouter, Response, status
from sqlalchemy import select

from app.api.deps import DbDep, UserDep
from app.api.routes.datasets import NOT_FOUND
from app.core.errors import AppError, ErrorCode
from app.db.models import Recipe, Workspace
from app.schemas.recipes import RecipeCreate, RecipeOut
from app.schemas.transforms import MAX_STEPS
from app.services.datasets import as_utc
from app.services.ownership import not_found, owned_dataset

router = APIRouter(tags=["recipes"])


def _out(recipe: Recipe) -> RecipeOut:
    return RecipeOut(id=recipe.id, name=recipe.name, steps=recipe.steps, created_at=as_utc(recipe.created_at))


@router.get("/recipes", response_model=list[RecipeOut], summary="Your saved recipes, newest first")
def list_recipes(user: UserDep, db: DbDep) -> list[RecipeOut]:
    query = (
        select(Recipe)
        .join(Workspace, Recipe.workspace_id == Workspace.id)
        .where(Workspace.owner_id == user.id)
        .order_by(Recipe.created_at.desc())
    )
    return [_out(r) for r in db.scalars(query)]


@router.post(
    "/recipes",
    status_code=status.HTTP_201_CREATED,
    response_model=RecipeOut,
    responses=NOT_FOUND,
    summary="Save the steps applied to a dataset",
)
def create_recipe(body: RecipeCreate, user: UserDep, db: DbDep) -> RecipeOut:
    dataset = owned_dataset(db, user, body.dataset_id)
    steps = [{"operation": s.operation, **s.parameters} for s in dataset.steps]
    if not steps:
        raise AppError(ErrorCode.NOTHING_TO_APPLY, "No steps have been applied to this dataset yet.")
    if len(steps) > MAX_STEPS:
        raise AppError(ErrorCode.INVALID_STEP, f"A recipe holds at most {MAX_STEPS} steps.")
    recipe = Recipe(workspace_id=dataset.workspace_id, name=body.name, steps=steps)
    db.add(recipe)
    db.commit()
    return _out(recipe)


@router.delete(
    "/recipes/{recipe_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    responses=NOT_FOUND,
)
def delete_recipe(recipe_id: uuid.UUID, user: UserDep, db: DbDep) -> Response:
    recipe = db.scalar(
        select(Recipe)
        .join(Workspace, Recipe.workspace_id == Workspace.id)
        .where(Recipe.id == recipe_id, Workspace.owner_id == user.id)
    )
    if recipe is None:
        raise not_found("The recipe")
    db.delete(recipe)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
