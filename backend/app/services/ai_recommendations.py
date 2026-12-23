"""AI recommendations (A5): a model explains the findings and proposes steps; code decides.

    report + data --summary (masked)--> prompt "recommend" v1 --gateway--> suggestions
                  --guardrails (ai_guardrails.py), dry run on the real data--> shown or blocked

What the model sees: column names and types, counts, value *shapes* ('Aaaaa', '9999-99-99'),
the few labels of short category columns, and each finding with masked examples. Never the
file. All of it sits inside <data> fences, so text in a cell cannot act as an instruction.

What the model cannot do: run anything. Accepted suggestions are stored as recommendations
with source "ai" and go through the same preview -> approve -> apply flow as rule-based ones
(A2), where the exact steps, the version and data removal are checked again.

When no provider answers, the run is stored as "unavailable" and the rule-based
recommendations (A3) are what the user sees: the product always works without AI.
"""

from __future__ import annotations

import logging
import uuid
from collections import Counter
from datetime import datetime, timezone

import pandas as pd
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, ErrorCode
from app.db.models import AIRun, Dataset, Recommendation
from app.llm import LLMGateway, TraceContext
from app.llm.masking import mask_text, shape_of
from app.llm.prompts import RECOMMEND, RecommendOut
from app.schemas.common import ColumnType
from app.schemas.recommendations import RecommendationList
from app.schemas.report import AnalysisReport
from app.services import ai_guardrails as guard
from app.services.ai_quota import check_quota
from app.services import recommendation_store as store
from app.services import recommendations as rules
from app.services.datasets import as_utc, current_version, ensure_available
from app.services.profiling import missing_mask
from app.services.storage import DatasetStorage

logger = logging.getLogger("app.ai")

MAX_FINDINGS = 15  # most important first; keeps the prompt small for free tiers
MAX_COLUMNS = 60
MAX_LABELS = 12  # a column with at most this many different values shows them (masked)
MAX_SHAPES = 3
MAX_FINDING_COLUMNS = 20

OPERATIONS = "\n".join(
    [
        'remove_duplicates  {"columns": [key columns] or omit for whole rows, "keep": "first"|"last"}'
        "  (removes rows)",
        "remove_empty_rows  {}  (removes rows where every cell is empty)",
        'trim_whitespace    {"columns": [..], "collapse_inner": true|false}',
        'change_case        {"columns": [..], "case": "lower"|"upper"|"title"}',
        'replace_values     {"column": "..", "from_value": "whole cell value",'
        ' "to_value": "existing label, placeholder or empty text", "match_case": true|false}',
        'handle_missing     {"column": "..", "strategy": "flag"|"fill"|"drop_rows",'
        ' "fill_value": "placeholder, only for fill"}  (drop_rows removes rows)',
        'convert_type       {"column": "..", "target": "number"|"date"|"boolean"|"text"}'
        "  (values that do not fit stay and are reported)",
        'standardize_dates  {"column": "..", "input_format": "auto" or a format, "output_format": "YYYY-MM-DD"}',
        'map_categories     {"column": "..", "mapping": {"variant": "existing label"}, "ignore_case": true|false}',
        "Date formats: YYYY-MM-DD, YYYY-MM-DD hh:mm:ss, YYYY-MM-DDThh:mm:ss, YYYY-MM-DD hh:mm,"
        " DD.MM.YYYY, DD.MM.YYYY hh:mm, DD/MM/YYYY, MM/DD/YYYY, YYYY/MM/DD.",
        'Every step also needs "operation" set to its name.',
    ]
)


# ---------------------------------------------------------------- what the model sees


def table_summary(report: AnalysisReport, frame: pd.DataFrame) -> dict:
    columns = []
    for profile in report.profile.columns[:MAX_COLUMNS]:
        name = profile.name
        entry: dict = {
            "name": name,
            "type": profile.inferred_type.value,
            "missing": profile.missing_count,
            "distinct": profile.distinct_count,
        }
        if name in frame.columns:
            values = frame[name][~missing_mask(frame[name])].astype(str)
            labels = profile.inferred_type in (ColumnType.CATEGORICAL, ColumnType.BOOLEAN, ColumnType.TEXT)
            if labels and profile.distinct_count <= MAX_LABELS:
                counts = Counter(values.str.strip())
                entry["values"] = {mask_text(v): n for v, n in counts.most_common(MAX_LABELS)}
            else:
                shapes = Counter(shape_of(v.strip()) for v in values.head(500))
                entry["shapes"] = [s for s, _ in shapes.most_common(MAX_SHAPES)]
        if profile.numeric_stats:
            entry["range"] = [profile.numeric_stats.min, profile.numeric_stats.max]
        columns.append(entry)
    return {"rows": report.profile.row_count, "columns": columns}


def known_findings(report: AnalysisReport, frame: pd.DataFrame) -> list[tuple[guard.KnownFinding, rules.Draft]]:
    """The findings the AI is asked about: the same ones the rule engine sees (so the two can
    be compared on equal terms, RQ3), most important first, under short ids F1, F2, ..."""
    drafts = rules.collect(report, frame)[:MAX_FINDINGS]
    return [
        (guard.KnownFinding(id=f"F{n}", rule_id=d.rule_id, finding=d.finding), d)
        for n, d in enumerate(drafts, start=1)
    ]


def findings_payload(items: list[tuple[guard.KnownFinding, rules.Draft]]) -> list[dict]:
    payload = []
    for known, _ in items:
        f = known.finding
        hidden = len(f.columns) - MAX_FINDING_COLUMNS
        extra = [f"... {hidden} more"] if hidden > 0 else []
        payload.append(
            {
                "id": known.id,
                "type": known.rule_id,
                "found_by": f.kind,
                "columns": f.columns[:MAX_FINDING_COLUMNS] + extra,
                "count": f.count,
                "rows": f.rows[:5],
                "examples": [mask_text(e)[:200] for e in f.examples],
                "review_only": known.review_only,
            }
        )
    return payload


# ---------------------------------------------------------------- the run


def latest_run(dataset: Dataset, analysis_id) -> AIRun | None:
    runs = [r for r in dataset.ai_runs if r.analysis_id == analysis_id]
    return max(runs, key=lambda r: as_utc(r.created_at)) if runs else None


def recommend(
    db: Session,
    storage: DatasetStorage,
    gateway: LLMGateway,
    dataset: Dataset,
    user_id: uuid.UUID,
    request_id: str | None = None,
    analysis_id=None,
    daily_limit: int = 0,
) -> RecommendationList:
    """AI recommendations for the newest report of the current version.

    Calling again for the same report returns the saved result without a new AI call,
    unless the last attempt found the AI unavailable (then it tries again)."""
    ensure_available(db, storage, dataset)
    version = current_version(dataset)
    analysis = store.latest_analysis(dataset, version.number, analysis_id)
    store.generate(db, storage, dataset, analysis.id)  # the rule-based ones are always there too

    previous = latest_run(dataset, analysis.id)
    if previous is not None and previous.status != "unavailable":
        return store.listing(dataset, version.number, analysis.id)

    check_quota(db, user_id, daily_limit)
    report = AnalysisReport.model_validate(analysis.report)
    frame = storage.load(version.storage_key)
    items = known_findings(report, frame)
    run = AIRun(
        id=uuid.uuid4(),
        dataset_id=dataset.id,
        analysis_id=analysis.id,
        version_number=version.number,
        user_id=user_id,
        created_at=datetime.now(timezone.utc),
        prompt_name=RECOMMEND.name,
        prompt_version=RECOMMEND.version,
        findings_sent=len(items),
        blocked=[],
    )

    if not items:
        run.status = "no_suggestions"
        run.message = "The report found nothing to fix."
        return _save(db, dataset, run, [], version.number, analysis.id)

    try:
        result = gateway.run(
            RECOMMEND,
            {
                "table": table_summary(report, frame),
                "findings": findings_payload(items),
                "operations": OPERATIONS,
            },
            TraceContext(user_id=user_id, dataset_id=dataset.id, request_id=request_id),
        )
    except AppError as exc:
        if exc.code is not ErrorCode.AI_UNAVAILABLE:
            raise
        run.status = "unavailable"
        run.message = str(exc)
        return _save(db, dataset, run, [], version.number, analysis.id)

    answer: RecommendOut = result.data  # type: ignore[assignment]
    run.provider, run.model, run.latency_ms = result.provider, result.model, result.latency_ms
    run.suggested = len(answer.recommendations)

    known = {k.id: k for k, _ in items}
    drafts = {k.id: d for k, d in items}
    types = {c.name: c.inferred_type for c in report.profile.columns}
    addressed: set[str] = set()
    rows: list[Recommendation] = []
    seen: Counter[str] = Counter()
    now = datetime.now(timezone.utc)
    for suggestion in answer.recommendations:
        verdict = guard.check(suggestion, known, frame, types, addressed)
        if not verdict.accepted:
            run.blocked.append(
                {
                    "finding_id": guard.clean_text(suggestion.finding_id, 20),
                    "title": verdict.title or "(no title)",
                    "reasons": [{"code": b.code, "message": b.message} for b in verdict.blocks],
                }
            )
            continue
        assert verdict.finding is not None
        addressed.add(verdict.finding.id)
        draft = drafts[verdict.finding.id]
        base = f"ai:{draft.rule_id}:{':'.join(draft.finding.columns[:3]) or '-'}"[:150]
        seen[base] += 1
        rows.append(
            Recommendation(
                analysis_id=analysis.id,
                version_number=version.number,
                key=f"{base}:{seen[base]}",
                priority=draft.priority,
                rule_id=draft.rule_id,
                source="ai",
                kind=verdict.kind,
                title=verdict.title[:255],
                explanation=verdict.explanation,
                risks=verdict.risks,
                finding=draft.finding.model_dump(mode="json"),
                steps=[s.model_dump(mode="json") for s in verdict.steps],
                alternatives=[],
                removes_data=verdict.removes_data,
                cells_changed=verdict.cells_changed,
                rows_removed=verdict.rows_removed,
                decision="pending",
                created_at=now,
                ai_meta={
                    "provider": result.provider,
                    "model": result.model,
                    "prompt": RECOMMEND.name,
                    "prompt_version": RECOMMEND.version,
                    "run_id": str(run.id),
                },
            )
        )

    run.accepted = len(rows)
    if not answer.recommendations:
        run.status = "no_suggestions"
    elif not run.blocked:
        run.status = "ok"
    elif rows:
        run.status = "partial"
    else:
        run.status = "all_blocked"
    logger.info(
        "AI recommendations v%d: %d suggested, %d accepted, %d blocked (%s/%s)",
        version.number, run.suggested, run.accepted, len(run.blocked), result.provider, result.model,
    )
    return _save(db, dataset, run, rows, version.number, analysis.id)


def _save(
    db: Session, dataset: Dataset, run: AIRun, rows: list[Recommendation], version: int, analysis_id
) -> RecommendationList:
    for row in rows:
        dataset.recommendations.append(row)
    dataset.ai_runs.append(run)
    try:
        db.commit()
    except IntegrityError:
        # A parallel request (a second tab) saved AI suggestions for this report a moment ago.
        db.rollback()
        db.expire_all()
        logger.info("AI recommendations for version %d were saved by a parallel request", version)
    return store.listing(dataset, version, analysis_id)
