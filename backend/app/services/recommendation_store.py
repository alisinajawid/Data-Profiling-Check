"""Saving, listing and closing recommendations (A3).

The rules in recommendations.py are pure; this module connects them to the database.
Generating twice for the same report is safe: rows are identified by (analysis, key).
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, ErrorCode
from app.db.models import AIRun, Analysis, Dataset, Recommendation
from app.schemas.recommendations import AIMeta, AIRunOut, RecommendationList, RecommendationOut
from app.schemas.report import AnalysisReport
from app.services import recommendations as rules
from app.services.datasets import as_utc, current_version, ensure_available
from app.services.storage import DatasetStorage

logger = logging.getLogger("app.recommendations")


def latest_analysis(dataset: Dataset, version: int, analysis_id=None) -> Analysis:
    candidates = [a for a in dataset.analyses if a.version_number == version]
    if analysis_id is not None:
        match = next((a for a in dataset.analyses if a.id == analysis_id), None)
        if match is None:
            raise AppError(ErrorCode.NOT_FOUND, "The analysis was not found for this dataset.")
        if match.version_number != version:
            raise AppError(
                ErrorCode.ANALYSIS_REQUIRED,
                f"That report is for version {match.version_number}, but the current version is {version}.",
                details={"current_version": version},
            )
        return match
    if not candidates:
        raise AppError(
            ErrorCode.ANALYSIS_REQUIRED,
            f"Run the checks on version {version} first: recommendations are based on a report of the "
            "current data.",
            details={"current_version": version},
        )
    return max(candidates, key=lambda a: as_utc(a.created_at))


def to_out(row: Recommendation, dataset: Dataset) -> RecommendationOut:
    return RecommendationOut(
        id=row.id,
        dataset_id=row.dataset_id,
        analysis_id=row.analysis_id,
        version=row.version_number,
        stale=row.version_number != dataset.current_version,
        rule_id=row.rule_id,
        source=row.source,  # type: ignore[arg-type]
        kind=row.kind,  # type: ignore[arg-type]
        title=row.title,
        explanation=row.explanation,
        risks=list(row.risks),
        finding=row.finding,  # type: ignore[arg-type]
        steps=row.steps,
        alternatives=row.alternatives,
        removes_data=row.removes_data,
        cells_changed=row.cells_changed,
        rows_removed=row.rows_removed,
        decision=row.decision,  # type: ignore[arg-type]
        created_at=as_utc(row.created_at),
        decided_at=as_utc(row.decided_at) if row.decided_at else None,
        ai=AIMeta.model_validate(row.ai_meta) if row.source == "ai" and row.ai_meta else None,
    )


def run_out(run: AIRun) -> AIRunOut:
    return AIRunOut(
        id=run.id,
        analysis_id=run.analysis_id,
        version=run.version_number,
        status=run.status,  # type: ignore[arg-type]
        provider=run.provider,
        model=run.model,
        prompt=run.prompt_name,
        prompt_version=run.prompt_version,
        latency_ms=run.latency_ms,
        findings_sent=run.findings_sent,
        suggested=run.suggested,
        accepted=run.accepted,
        blocked=run.blocked,  # type: ignore[arg-type]
        message=run.message,
        created_at=as_utc(run.created_at),
    )


def listing(dataset: Dataset, version: int, analysis_id=None) -> RecommendationList:
    rows = [
        r
        for r in dataset.recommendations
        if r.version_number == version
        and r.analysis_id is not None  # plain-language plans (A6) are not report suggestions
        and (analysis_id is None or r.analysis_id == analysis_id)
    ]
    if analysis_id is None and rows:
        newest = max(rows, key=lambda r: as_utc(r.created_at)).analysis_id
        rows = [r for r in rows if r.analysis_id == newest]
        analysis_id = newest
    rows.sort(key=lambda r: (r.priority, r.source != "ai", r.title))
    runs = [r for r in dataset.ai_runs if analysis_id is not None and r.analysis_id == analysis_id]
    newest_run = max(runs, key=lambda r: as_utc(r.created_at)) if runs else None
    return RecommendationList(
        dataset_id=dataset.id,
        version=version,
        analysis_id=analysis_id,
        items=[to_out(r, dataset) for r in rows],
        ai_run=run_out(newest_run) if newest_run else None,
    )


def generate(
    db: Session, storage: DatasetStorage, dataset: Dataset, analysis_id=None
) -> RecommendationList:
    """Recommendations for the newest report of the current version (idempotent)."""
    ensure_available(db, storage, dataset)
    version = current_version(dataset)
    analysis = latest_analysis(dataset, version.number, analysis_id)
    existing = {r.key for r in dataset.recommendations if r.analysis_id == analysis.id}
    if not existing:
        report = AnalysisReport.model_validate(analysis.report)
        frame = storage.load(version.storage_key)
        now = datetime.now(timezone.utc)
        # A suggestion the user dismissed stays dismissed while the finding is unchanged
        # (same rule, same column, same affected rows), so it does not return after every step.
        dismissed = {
            (r.key.rsplit(":", 1)[0], r.finding["count"], tuple(r.finding["rows"]))
            for r in dataset.recommendations
            if r.decision == "rejected"
        }
        for item in rules.build(report, frame):
            carried = (item.key.rsplit(":", 1)[0], item.finding.count, tuple(item.finding.rows)) in dismissed
            dataset.recommendations.append(
                Recommendation(
                    analysis_id=analysis.id,
                    version_number=version.number,
                    key=item.key,
                    priority=item.priority,
                    rule_id=item.rule_id,
                    source="rule",
                    kind=item.kind,
                    title=item.title,
                    explanation=item.explanation,
                    risks=item.risks,
                    finding=item.finding.model_dump(mode="json"),
                    steps=[s.model_dump(mode="json") for s in item.steps],
                    alternatives=[a.model_dump(mode="json") for a in item.alternatives],
                    removes_data=item.removes_data,
                    cells_changed=item.cells_changed,
                    rows_removed=item.rows_removed,
                    decision="rejected" if carried else "pending",
                    created_at=now,
                    decided_at=now if carried else None,
                )
            )
        try:
            db.commit()
        except IntegrityError:
            # Another request (a second tab, or the page asking twice) saved the same
            # recommendations a moment ago: theirs are identical, so use them.
            db.rollback()
            db.expire_all()
            logger.info("Recommendations for version %d were saved by a parallel request", version.number)
        else:
            logger.info("Generated %d recommendation(s) for version %d", len(dataset.recommendations), version.number)
    return listing(dataset, version.number, analysis.id)


def reject(db: Session, dataset: Dataset, recommendation_id) -> RecommendationOut:
    row = next((r for r in dataset.recommendations if r.id == recommendation_id), None)
    if row is None:
        raise AppError(ErrorCode.NOT_FOUND, "The recommendation was not found.")
    if row.decision != "pending":
        raise AppError(
            ErrorCode.RECOMMENDATION_CLOSED,
            f"This recommendation was already {row.decision}.",
            details={"decision": row.decision},
        )
    row.decision = "rejected"
    row.decided_at = datetime.now(timezone.utc)
    db.commit()
    return to_out(row, dataset)
