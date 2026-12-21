"""Recommendations: suggested cleaning steps for the findings of a report (A3).

Nothing here changes data. A recommendation is applied through the normal
preview -> approve -> apply flow (POST /datasets/{id}/apply with recommendation_id).
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Request

from app.api.deps import DbDep, StorageDep, UserDep
from app.api.routes.datasets import GONE, NOT_FOUND
from app.schemas.common import ErrorResponse
from app.schemas.ai_assist import AskRequest, AskResult, RulesResult
from app.schemas.plan import PlanRequest, PlanResult
from app.schemas.recommendations import GenerateRequest, RecommendationList, RecommendationOut
from app.services import ai_assist
from app.services import ai_recommendations as ai
from app.services import planning
from app.services import recommendation_store as store
from app.services.ownership import owned_dataset

router = APIRouter(tags=["recommendations"])


@router.post(
    "/datasets/{dataset_id}/recommendations",
    response_model=RecommendationList,
    responses={
        **NOT_FOUND,
        **GONE,
        409: {"model": ErrorResponse, "description": "analysis_required: run the checks on the current version"},
    },
    summary="Recommendations for the newest report of the current version",
)
def generate(
    dataset_id: uuid.UUID,
    user: UserDep,
    db: DbDep,
    storage: StorageDep,
    body: GenerateRequest | None = None,
) -> RecommendationList:
    """Same report in, same recommendations out: calling again returns the saved ones."""
    dataset = owned_dataset(db, user, dataset_id)
    return store.generate(db, storage, dataset, body.analysis_id if body else None)


@router.post(
    "/datasets/{dataset_id}/recommendations/ai",
    response_model=RecommendationList,
    responses={
        **NOT_FOUND,
        **GONE,
        409: {"model": ErrorResponse, "description": "analysis_required: run the checks on the current version"},
    },
    summary="Ask the AI for recommendations (checked by the guardrails before they are shown)",
)
def generate_ai(
    dataset_id: uuid.UUID,
    request: Request,
    user: UserDep,
    db: DbDep,
    storage: StorageDep,
    body: GenerateRequest | None = None,
) -> RecommendationList:
    """Sends a masked summary (never the file) to the configured AI provider. Suggestions that
    fail a guardrail are not shown; they are listed in `ai_run.blocked` with the reason. When
    no provider answers, `ai_run.status` is 'unavailable' and the list holds the rule-based
    recommendations only. Calling again for the same report returns the saved result."""
    dataset = owned_dataset(db, user, dataset_id)
    return ai.recommend(
        db,
        storage,
        request.app.state.gateway,
        dataset,
        user.id,
        getattr(request.state, "request_id", None),
        body.analysis_id if body else None,
        daily_limit=request.app.state.settings.ai_daily_limit,
    )


@router.get(
    "/datasets/{dataset_id}/recommendations",
    response_model=RecommendationList,
    responses=NOT_FOUND,
    summary="Saved recommendations of a version (default: the current one)",
)
def list_recommendations(
    dataset_id: uuid.UUID,
    user: UserDep,
    db: DbDep,
    version: Annotated[int | None, Query(ge=1)] = None,
) -> RecommendationList:
    dataset = owned_dataset(db, user, dataset_id)
    return store.listing(dataset, version or dataset.current_version)


@router.post(
    "/datasets/{dataset_id}/recommendations/{recommendation_id}/reject",
    response_model=RecommendationOut,
    responses={**NOT_FOUND, 409: {"model": ErrorResponse, "description": "recommendation_closed"}},
    summary="Dismiss a recommendation (changes no data)",
)
def reject(dataset_id: uuid.UUID, recommendation_id: uuid.UUID, user: UserDep, db: DbDep) -> RecommendationOut:
    dataset = owned_dataset(db, user, dataset_id)
    return store.reject(db, dataset, recommendation_id)


@router.post(
    "/datasets/{dataset_id}/plan",
    response_model=PlanResult,
    responses={
        **NOT_FOUND,
        **GONE,
        409: {"model": ErrorResponse, "description": "analysis_required: run the checks on the current version"},
    },
    summary="Turn a plain-language request into a checked plan (changes nothing)",
)
def plan(
    dataset_id: uuid.UUID,
    body: PlanRequest,
    request: Request,
    user: UserDep,
    db: DbDep,
    storage: StorageDep,
) -> PlanResult:
    """The returned steps go through preview -> approve -> apply like any other."""
    dataset = owned_dataset(db, user, dataset_id)
    return planning.make_plan(
        db,
        storage,
        request.app.state.gateway,
        dataset,
        user.id,
        body.request,
        getattr(request.state, "request_id", None),
        daily_limit=request.app.state.settings.ai_daily_limit,
    )


AI_ERRORS = {
    **NOT_FOUND,
    **GONE,
    409: {"model": ErrorResponse, "description": "analysis_required: run the checks on the current version"},
    429: {"model": ErrorResponse, "description": "ai_limit_reached: the daily AI limit is used up"},
}


@router.post(
    "/datasets/{dataset_id}/rules/suggest",
    response_model=RulesResult,
    responses=AI_ERRORS,
    summary="AI-suggested quality rules, checked against the table (runs nothing)",
)
def suggest_rules(dataset_id: uuid.UUID, request: Request, user: UserDep, db: DbDep, storage: StorageDep) -> RulesResult:
    dataset = owned_dataset(db, user, dataset_id)
    return ai_assist.suggest_rules(
        db, storage, request.app.state.gateway, dataset, user.id,
        getattr(request.state, "request_id", None), daily_limit=request.app.state.settings.ai_daily_limit,
    )  # fmt: skip


@router.post(
    "/datasets/{dataset_id}/ask",
    response_model=AskResult,
    responses=AI_ERRORS,
    summary="Ask a question about the data; the AI sees a masked summary, never the rows",
)
def ask(
    dataset_id: uuid.UUID, body: AskRequest, request: Request, user: UserDep, db: DbDep, storage: StorageDep
) -> AskResult:
    dataset = owned_dataset(db, user, dataset_id)
    return ai_assist.answer_question(
        db, storage, request.app.state.gateway, dataset, user.id, body.question,
        getattr(request.state, "request_id", None), daily_limit=request.app.state.settings.ai_daily_limit,
    )  # fmt: skip
