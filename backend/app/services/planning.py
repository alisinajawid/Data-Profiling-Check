"""Plain-language requests (A6): the model proposes steps, this module decides.

    request + masked table summary -> prompt "plan" -> check_plan (same rules as A5,
    dry run on the real data) -> stored as an AI suggestion -> preview -> approve -> apply

All or nothing: if one step fails a check, the whole plan is refused, because later
steps may depend on it. Every run is recorded in ai_runs for the evaluation.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone

import pandas as pd
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.errors import AppError, ErrorCode
from app.db.models import AIRun, Dataset, Recommendation
from app.llm import LLMGateway, TraceContext
from app.llm.masking import mask_text
from app.llm.prompts import PLAN, PlanOut
from app.schemas.common import ColumnType
from app.schemas.plan import PlanBlock, PlanResult
from app.schemas.report import AnalysisReport
from app.schemas.transforms import Step, StepPreview
from app.services import ai_guardrails as guard
from app.services.ai_quota import check_quota
from app.services import recommendation_store as store
from app.services.ai_recommendations import OPERATIONS, table_summary
from app.services.datasets import current_version, ensure_available
from app.services.storage import DatasetStorage
from app.services.transforms import run_steps

MAX_PLAN_STEPS = 8
ALLOWED = (*guard.ALLOWED_OPERATIONS, "rename_drop_columns")  # asked for by the user, so allowed here


def planning_operations() -> str:
    return (
        OPERATIONS
        + '\nrename_drop_columns {"rename": {"old": "new"}, "drop": ["column"]}'
        + "  (dropping removes data; only when the request asks for it)"
    )


@dataclass
class PlanCheck:
    steps: list[Step] = field(default_factory=list)
    previews: list[StepPreview] = field(default_factory=list)
    blocks: list[PlanBlock] = field(default_factory=list)


def _asked_for(value: str, request: str) -> bool:
    """The person typed this value themselves, as a whole word or phrase."""
    wanted = guard.norm(value)
    return bool(wanted) and re.search(rf"(?<!\w){re.escape(wanted)}(?!\w)", guard.norm(request)) is not None


def check_plan(
    raw_steps: list[dict], frame: pd.DataFrame, types: dict[str, ColumnType], request: str
) -> PlanCheck:
    """Guardrails for a whole plan. Steps are checked against the data as it is after the
    steps before them, so a column renamed by step 1 is known to step 2."""
    result = PlanCheck()

    def block(code: str, message: str) -> PlanCheck:
        return PlanCheck(blocks=[PlanBlock(code=code, message=message)])

    if len(raw_steps) > MAX_PLAN_STEPS:
        return block("too_many_steps", f"The plan has {len(raw_steps)} steps; at most {MAX_PLAN_STEPS} are allowed.")

    current = frame.reset_index(drop=True)
    kinds = dict(types)
    for number, raw in enumerate(raw_steps, start=1):
        operation = raw.get("operation")
        if operation not in ALLOWED:
            return block("operation_not_allowed", f"Step {number} uses '{operation}', which is not an operation.")
        try:
            step = guard.STEP.validate_python(raw)
        except ValidationError as exc:
            first = exc.errors()[0]
            return block("invalid_parameters", f"Step {number} has invalid parameters: {first.get('msg')}.")
        problem = guard.type_problem(step, kinds)
        if problem:
            return block("wrong_column_type", f"Step {number}: {problem}.")
        invented = [v for v in guard.new_values(step, current) if not _asked_for(v, request)]
        if invented:
            shown = ", ".join(f"'{guard.clean_text(v, 40)}'" for v in invented[:3])
            return block("invented_value", f"Step {number} would write values you did not ask for: {shown}.")
        try:
            preview, current = next(iter(run_steps(current, [step])))
        except AppError as exc:
            return block("not_executable", f"Step {number} cannot run on this data: {exc}")
        for old, new in preview.columns_renamed.items():
            if old in kinds:
                kinds[new] = kinds.pop(old)
        result.steps.append(step)
        result.previews.append(preview)

    if not any(p.changes_anything for p in result.previews):
        return block("no_effect", "The data is already like that: the steps would not change anything.")
    removed = sum(p.rows_removed for p in result.previews)
    if len(frame) and removed > len(frame) * guard.MAX_ROW_REMOVAL_SHARE:
        return block("removes_too_much", f"The plan would remove {removed:,} of {len(frame):,} rows (more than half).")
    return result


def make_plan(
    db: Session,
    storage: DatasetStorage,
    gateway: LLMGateway,
    dataset: Dataset,
    user_id: uuid.UUID,
    request: str,
    request_id: str | None = None,
    daily_limit: int = 0,
) -> PlanResult:
    ensure_available(db, storage, dataset)
    version = current_version(dataset)
    analysis = store.latest_analysis(dataset, version.number)
    check_quota(db, user_id, daily_limit)
    report = AnalysisReport.model_validate(analysis.report)
    frame = storage.load(version.storage_key)
    now = datetime.now(timezone.utc)
    run = AIRun(
        id=uuid.uuid4(),
        dataset_id=dataset.id,
        version_number=version.number,
        user_id=user_id,
        created_at=now,
        task="plan",
        prompt_name=PLAN.name,
        prompt_version=PLAN.version,
        blocked=[],
    )

    def finish(status: str, **fields) -> PlanResult:
        dataset.ai_runs.append(run)
        db.commit()
        return PlanResult(status=status, version=version.number, provider=run.provider, model=run.model, **fields)

    try:
        result = gateway.run(
            PLAN,
            {
                "table": table_summary(report, frame),
                "request": mask_text(request),
                "operations": planning_operations(),
            },
            TraceContext(user_id=user_id, dataset_id=dataset.id, request_id=request_id),
        )
    except AppError as exc:
        if exc.code is not ErrorCode.AI_UNAVAILABLE:
            raise
        run.status, run.message = "unavailable", str(exc)
        return finish("unavailable", message="The AI is not available. You can still build the steps yourself.")

    answer: PlanOut = result.data  # type: ignore[assignment]
    run.provider, run.model, run.latency_ms = result.provider, result.model, result.latency_ms
    run.suggested = len(answer.steps)
    if not answer.steps:
        run.status = "no_suggestions"
        reason = guard.clean_text(answer.cannot_do, guard.MAX_EXPLANATION)
        return finish("no_plan", message=reason or "No steps were proposed for this request.")

    types = {c.name: c.inferred_type for c in report.profile.columns}
    checked = check_plan(answer.steps, frame, types, request)
    if checked.blocks:
        run.status = "all_blocked"
        run.blocked = [{"finding_id": "-", "title": "plan", "reasons": [b.model_dump() for b in checked.blocks]}]
        return finish("blocked", blocked=checked.blocks, message=checked.blocks[0].message)

    explanation = guard.clean_text(answer.explanation, guard.MAX_EXPLANATION)
    steps = [s.model_dump(mode="json") for s in checked.steps]
    removes = any(p.removes_data for p in checked.previews)
    suggestion = Recommendation(
        id=uuid.uuid4(),
        analysis_id=None,
        version_number=version.number,
        key=f"plan:{run.id}",
        priority=0,
        rule_id="plan",
        source="ai",
        kind="fix",
        title=guard.clean_text(request, guard.MAX_TITLE),
        explanation=explanation,
        risks=[],
        finding={},
        steps=steps,
        alternatives=[],
        removes_data=removes,
        cells_changed=sum(p.cells_changed for p in checked.previews),
        rows_removed=sum(p.rows_removed for p in checked.previews),
        decision="pending",
        created_at=now,
        ai_meta={
            "provider": result.provider,
            "model": result.model,
            "prompt": PLAN.name,
            "prompt_version": PLAN.version,
            "run_id": str(run.id),
        },
    )
    dataset.recommendations.append(suggestion)
    run.status, run.accepted = "ok", len(steps)
    return finish(
        "ok", steps=steps, explanation=explanation, removes_data=removes, recommendation_id=suggestion.id
    )
