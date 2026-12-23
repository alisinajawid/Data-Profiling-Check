"""AI-suggested rules and questions about the data (A7), and the daily AI limit (A9).

The model sees the same masked summary as for suggestions (never the rows). Suggested rules
are checked against the table here and only returned: they run when the person sends them
to /analyze. Answers are plain text, cleaned like every other AI text.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.errors import AppError, ErrorCode
from app.db.models import AIRun, Dataset
from app.llm import LLMGateway, TraceContext
from app.llm.masking import mask_text
from app.llm.prompts import ASK, RULES, AskOut, RulesOut
from app.schemas.ai_assist import AskResult, RuleDrop, RuleNote, RulesResult
from app.schemas.analysis_config import AnalysisConfig, DateRule, RangeRule
from app.schemas.common import ColumnType
from app.schemas.report import AnalysisReport
from app.services import ai_guardrails as guard
from app.services.ai_quota import check_quota
from app.services import recommendation_store as store
from app.services.ai_recommendations import table_summary
from app.services.datasets import current_version, ensure_available
from app.services.profiling import DATE_FORMATS
from app.services.storage import DatasetStorage

MAX_ANSWER = 1500
DATE_LABELS = {label: code for code, label in DATE_FORMATS}
DATE_CODES = {code for code, _ in DATE_FORMATS}

# ---------------------------------------------------------------- shared


def _context(db, storage, dataset):
    ensure_available(db, storage, dataset)
    version = current_version(dataset)
    analysis = store.latest_analysis(dataset, version.number)
    report = AnalysisReport.model_validate(analysis.report)
    return version, analysis, report, storage.load(version.storage_key)


def _run(dataset, version, analysis, user_id, prompt) -> AIRun:
    return AIRun(
        id=uuid.uuid4(),
        dataset_id=dataset.id,
        analysis_id=analysis.id,
        version_number=version.number,
        user_id=user_id,
        created_at=datetime.now(timezone.utc),
        task=prompt.name,
        prompt_name=prompt.name,
        prompt_version=prompt.version,
        blocked=[],
    )


def _call(db, gateway, dataset, run, prompt, variables, user_id, request_id):
    """The model's answer, or None when no provider answered (the run is saved either way)."""
    try:
        result = gateway.run(prompt, variables, TraceContext(user_id=user_id, dataset_id=dataset.id, request_id=request_id))
    except AppError as exc:
        if exc.code is not ErrorCode.AI_UNAVAILABLE:
            raise
        run.status, run.message = "unavailable", str(exc)
        dataset.ai_runs.append(run)
        db.commit()
        return None
    run.provider, run.model, run.latency_ms = result.provider, result.model, result.latency_ms
    return result


# ---------------------------------------------------------------- suggested rules


def check_rules(answer: RulesOut, report: AnalysisReport) -> tuple[dict[str, Any], list[RuleNote], list[RuleDrop]]:
    types = {c.name: c.inferred_type for c in report.profile.columns}
    kept: dict[str, Any] = {"required_columns": [], "key_columns": [], "range_rules": [], "date_rules": []}
    notes: list[RuleNote] = []
    dropped: list[RuleDrop] = []

    def why(text: object) -> str:
        return guard.clean_text(text, 200)

    for field, label in (("required_columns", "required"), ("key_columns", "unique")):
        for column in dict.fromkeys(str(c) for c in getattr(answer, field)):
            if column not in types:
                dropped.append(RuleDrop(rule=f"{label}: {column}"[:120], reason="There is no such column."))
            else:
                kept[field].append(column)
        if kept[field] and answer.why.get(field):
            notes.append(RuleNote(rule=f"{label}: {', '.join(kept[field])}", why=why(answer.why[field])))

    for raw in answer.range_rules:
        column = str(raw.get("column", ""))
        name = f"range: {column}"[:120]
        if column not in types:
            dropped.append(RuleDrop(rule=name, reason="There is no such column."))
            continue
        if types[column] is not ColumnType.NUMERIC:
            dropped.append(RuleDrop(rule=name, reason=f"{column} does not hold numbers."))
            continue
        try:
            rule = RangeRule(column=column, min=raw.get("min"), max=raw.get("max"))
        except ValidationError:
            dropped.append(RuleDrop(rule=name, reason="The minimum and maximum do not make a valid range."))
            continue
        kept["range_rules"].append(rule)
        if raw.get("why"):
            notes.append(RuleNote(rule=name, why=why(raw["why"])))

    for raw in answer.date_rules:
        column, given = str(raw.get("column", "")), str(raw.get("format", ""))
        name = f"date: {column}"[:120]
        code = DATE_LABELS.get(given) or (given if given in DATE_CODES else None)
        if column not in types:
            dropped.append(RuleDrop(rule=name, reason="There is no such column."))
        elif code is None:
            dropped.append(RuleDrop(rule=name, reason="The date format is not one the checks know."))
        elif any(r.column == column for r in kept["date_rules"]):
            dropped.append(RuleDrop(rule=name, reason="Only one date rule per column."))
        else:
            kept["date_rules"].append(DateRule(column=column, format=code))
            if raw.get("why"):
                notes.append(RuleNote(rule=name, why=why(raw["why"])))
    return kept, notes, dropped


def suggest_rules(
    db: Session,
    storage: DatasetStorage,
    gateway: LLMGateway,
    dataset: Dataset,
    user_id: uuid.UUID,
    request_id: str | None = None,
    daily_limit: int = 0,
) -> RulesResult:
    version, analysis, report, frame = _context(db, storage, dataset)
    check_quota(db, user_id, daily_limit)
    run = _run(dataset, version, analysis, user_id, RULES)
    formats = [label for _, label in DATE_FORMATS]
    result = _call(db, gateway, dataset, run, RULES, {"table": table_summary(report, frame), "date_formats": formats},
                   user_id, request_id)  # fmt: skip
    if result is None:
        return RulesResult(status="unavailable", message="The AI is not available. You can still write the rules yourself.")

    answer: RulesOut = result.data  # type: ignore[assignment]
    kept, notes, dropped = check_rules(answer, report)
    total = sum(len(v) for v in kept.values())
    run.suggested, run.accepted = total + len(dropped), total
    run.blocked = [{"finding_id": "-", "title": d.rule, "reasons": [{"code": "rule_dropped", "message": d.reason}]}
                   for d in dropped]  # fmt: skip
    run.status = "ok" if total else "no_suggestions"
    dataset.ai_runs.append(run)
    db.commit()
    meta = {"provider": result.provider, "model": result.model}
    if not total:
        return RulesResult(status="no_rules", dropped=dropped, message="No rule fitted this table.", **meta)
    current = report.config
    config = AnalysisConfig(
        record_id_column=current.record_id_column,
        check_duplicate_rows=current.check_duplicate_rows,
        anomaly=current.anomaly,
        sheet_name=current.sheet_name,
        **kept,
    )
    return RulesResult(status="ok", config=config, reasons=notes, dropped=dropped, **meta)


# ---------------------------------------------------------------- questions


def checks_summary(report: AnalysisReport) -> dict:
    return {
        "checks": [
            {"check": c.check_id, "column": c.column, "rule": mask_text(c.rule), "status": c.status.value,
             "failed": c.failed_count}  # fmt: skip
            for c in report.quality_checks
        ],
        "possible_anomalies": {a.method.value: a.flag_count for a in report.anomalies},
        "problem_values": report.summary.quality_issue_count,
    }


def answer_question(
    db: Session,
    storage: DatasetStorage,
    gateway: LLMGateway,
    dataset: Dataset,
    user_id: uuid.UUID,
    question: str,
    request_id: str | None = None,
    daily_limit: int = 0,
) -> AskResult:
    version, analysis, report, frame = _context(db, storage, dataset)
    check_quota(db, user_id, daily_limit)
    run = _run(dataset, version, analysis, user_id, ASK)
    variables = {"table": table_summary(report, frame), "checks": checks_summary(report), "question": mask_text(question)}
    result = _call(db, gateway, dataset, run, ASK, variables, user_id, request_id)
    if result is None:
        return AskResult(status="unavailable", message="The AI is not available right now.")
    answer: AskOut = result.data  # type: ignore[assignment]
    run.status, run.suggested, run.accepted = "ok", 1, 1
    dataset.ai_runs.append(run)
    db.commit()
    return AskResult(status="ok", answer=guard.clean_text(answer.answer, MAX_ANSWER), provider=result.provider,
                     model=result.model)  # fmt: skip
