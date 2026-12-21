"""Saved recipes (A8)."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints

RecipeName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class RecipeCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dataset_id: UUID
    name: RecipeName


class RecipeOut(BaseModel):
    id: UUID
    name: str
    steps: list[dict]
    created_at: datetime
