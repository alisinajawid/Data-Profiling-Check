"""The guardrail validator (A5): every AI suggestion is checked here before anyone sees it.

The model only proposes. This module decides, with plain code and the real data, whether a
proposal may be shown. A suggestion is blocked when any check fails, and every reason is
kept, so the evaluation (E3) can count what was blocked and why.

    G1  unknown_finding       it must point to a real finding of the report
    G2  duplicate_finding     at most one AI suggestion per finding
    G3  review_only_finding   anomalies and wrong totals are for a person to decide
    G4  no_steps / too_many_steps
    G5  operation_not_allowed only operations on the allowlist (no renaming or dropping columns)
    G6  invalid_parameters    the step must match the operation's parameter schema
    G7  unknown_column        every column must exist in the current version
    G8  off_target            a step may only touch the columns of its finding
    G9  wrong_column_type     e.g. no date conversion on a number column
    G10 invented_value        no new values: only blanks, placeholders or labels already present
    G11 not_executable        the steps must run on the real data (dry run)
    G12 no_effect             and change something
    G13 removes_too_much      never more than half of the rows
    G14 no_explanation        a suggestion must explain itself in words

Text the model wrote is cleaned too: tags and control characters removed, personal data
masked, lengths capped. Nothing the model writes is ever run as code, SQL or a shell command;
the only thing that can run is a registry step, and only after the user approves it (A2).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

import pandas as pd
from pydantic import TypeAdapter, ValidationError

from app.core.errors import AppError
from app.llm.masking import mask_text
from app.llm.prompts import AISuggestion
from app.schemas.common import ColumnType
from app.schemas.recommendations import FindingRef
from app.schemas.transforms import Step, StepPreview
from app.services.profiling import missing_mask
from app.services.transforms import run_steps

ALLOWED_OPERATIONS = (
    "remove_duplicates",
    "remove_empty_rows",
    "trim_whitespace",
    "change_case",
    "replace_values",
    "handle_missing",
    "convert_type",
    "standardize_dates",
    "map_categories",
)
REVIEW_ONLY_RULES = frozenset({"anomaly_review", "inconsistent_total"})
PLACEHOLDERS = frozenset({"unknown", "not given", "missing", "n/a", "none given", "not known"})
MAX_STEPS = 4
MAX_ROW_REMOVAL_SHARE = 0.5
MAX_TITLE = 120
MAX_EXPLANATION = 700
MAX_RISK = 200
MAX_RISKS = 4

STEP = TypeAdapter(Step)
TAG = re.compile(r"<[^<>]{0,300}>")
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")

# Column types an operation must not be used on.
FORBIDDEN_TYPES: dict[str, frozenset[ColumnType]] = {
    "change_case": frozenset({ColumnType.NUMERIC, ColumnType.DATE, ColumnType.BOOLEAN}),
    "standardize_dates": frozenset({ColumnType.NUMERIC, ColumnType.BOOLEAN}),
    "convert_type:date": frozenset({ColumnType.NUMERIC, ColumnType.BOOLEAN}),
    "convert_type:number": frozenset({ColumnType.DATE, ColumnType.BOOLEAN}),
    "convert_type:boolean": frozenset({ColumnType.DATE}),
}


@dataclass(frozen=True)
class Block:
    code: str
    message: str


@dataclass(frozen=True)
class KnownFinding:
    """A finding the AI may address (from the report), under the id the prompt showed."""

    id: str
    rule_id: str
    finding: FindingRef

    @property
    def review_only(self) -> bool:
        return self.rule_id in REVIEW_ONLY_RULES


@dataclass
class Verdict:
    suggestion: AISuggestion
    finding: KnownFinding | None
    blocks: list[Block] = field(default_factory=list)
    title: str = ""
    explanation: str = ""
    risks: list[str] = field(default_factory=list)
    kind: str = "fix"
    steps: list[Step] = field(default_factory=list)
    previews: list[StepPreview] = field(default_factory=list)

    @property
    def accepted(self) -> bool:
        return not self.blocks

    @property
    def removes_data(self) -> bool:
        return any(p.removes_data for p in self.previews)

    @property
    def cells_changed(self) -> int:
        return sum(p.cells_changed for p in self.previews)

    @property
    def rows_removed(self) -> int:
        return sum(p.rows_removed for p in self.previews)


# ---------------------------------------------------------------- text


def clean_text(text: object, limit: int) -> str:
    """Model text as safe plain text: no tags, no control characters, personal data masked."""
    value = CONTROL.sub(" ", str(text or ""))
    value = TAG.sub("", value)
    value = mask_text(value)
    value = re.sub(r"\s+", " ", value).strip()
    return value if len(value) <= limit else value[: limit - 1].rstrip() + "…"


# ---------------------------------------------------------------- helpers


def referenced_columns(step: dict[str, Any]) -> list[str]:
    """Existing columns a raw step reads or changes (a flag column is new, so not listed)."""
    names: list[str] = []
    if isinstance(step.get("column"), str):
        names.append(step["column"])
    columns = step.get("columns")
    if isinstance(columns, list):
        names += [c for c in columns if isinstance(c, str)]
    return names


def existing_values(frame: pd.DataFrame, column: str) -> set[str]:
    values = frame[column][~missing_mask(frame[column])].astype(str).str.strip()
    return {v.casefold() for v in values.unique()}


def norm(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip().casefold()


def as_number(value: str) -> float | None:
    """'12,5' and '12.5' are the same number written two ways (decimal comma)."""
    text = value.strip().replace(" ", "")
    if re.fullmatch(r"-?\d+,\d+", text):
        text = text.replace(",", ".")
    try:
        return float(text)
    except ValueError:
        return None


def same_value(old: str, new: str) -> bool:
    """True when `new` is `old` written differently: case, spacing or decimal comma."""
    if norm(old) == norm(new):
        return True
    a, b = as_number(old), as_number(new)
    return a is not None and a == b


def new_values(step: Step, frame: pd.DataFrame) -> list[str]:
    """Values a step would write that are neither blank, a placeholder, already in the
    column, nor the value they replace written differently (case, spacing, decimal comma)."""
    pairs: list[tuple[str, str]] = []
    column = getattr(step, "column", None)
    if step.operation == "replace_values":
        pairs = [(step.from_value, step.to_value)]
    elif step.operation == "map_categories":
        pairs = list(step.mapping.items())
    elif step.operation == "handle_missing" and step.strategy == "fill":
        fill = step.fill_value or ""
        return [] if norm(fill) in PLACEHOLDERS else [fill]
    if not pairs or column not in frame.columns:
        return []
    present = existing_values(frame, column)
    invented = []
    for old, new in pairs:
        if new.strip() == "" or norm(new) in PLACEHOLDERS or norm(new) in present or same_value(old, new):
            continue
        invented.append(new)
    return invented


def type_problem(step: Step, types: dict[str, ColumnType]) -> str | None:
    key = step.operation if step.operation != "convert_type" else f"convert_type:{step.target}"
    forbidden = FORBIDDEN_TYPES.get(key)
    if not forbidden:
        return None
    columns = list(getattr(step, "columns", None) or []) or [getattr(step, "column", "")]
    for column in columns:
        kind = types.get(column)
        if kind in forbidden:
            return f"'{step.operation}' does not suit column '{column}', which holds {kind.value} values"
    return None


# ---------------------------------------------------------------- the check


def check(
    suggestion: AISuggestion,
    findings: dict[str, KnownFinding],
    frame: pd.DataFrame,
    types: dict[str, ColumnType],
    already_addressed: set[str],
) -> Verdict:
    """Run every guardrail on one suggestion. `already_addressed` holds finding ids that an
    earlier suggestion in the same answer took; the caller adds this one if it is accepted."""
    known = findings.get(suggestion.finding_id.strip())
    verdict = Verdict(suggestion=suggestion, finding=known, kind=suggestion.kind)
    verdict.title = clean_text(suggestion.title, MAX_TITLE)
    verdict.explanation = clean_text(suggestion.explanation, MAX_EXPLANATION)
    verdict.risks = [r for r in (clean_text(x, MAX_RISK) for x in suggestion.risks[:MAX_RISKS]) if r]

    def block(code: str, message: str) -> Verdict:
        verdict.blocks.append(Block(code, message))
        return verdict

    if known is None:
        return block("unknown_finding", f"It points to finding '{suggestion.finding_id}', which does not exist.")
    if known.id in already_addressed:
        return block("duplicate_finding", f"Finding {known.id} already has an AI suggestion.")
    if not verdict.title or not verdict.explanation:
        block("no_explanation", "It has no title or no explanation.")

    if known.review_only:
        if suggestion.kind == "fix" or suggestion.steps:
            block(
                "review_only_finding",
                "This finding needs a person's decision; no operation can know the right value.",
            )
        verdict.kind = "review"
        return verdict
    if suggestion.kind == "review":
        verdict.steps = []
        return verdict  # asking a person to look is always allowed

    raw_steps = suggestion.steps
    if not raw_steps:
        return block("no_steps", "It is a fix without any steps.")
    if len(raw_steps) > MAX_STEPS:
        return block("too_many_steps", f"It has {len(raw_steps)} steps; at most {MAX_STEPS} are allowed.")

    target = set(known.finding.columns)
    columns = [str(c) for c in frame.columns]
    parsed: list[Step] = []
    for number, raw in enumerate(raw_steps, start=1):
        operation = raw.get("operation") if isinstance(raw, dict) else None
        if operation not in ALLOWED_OPERATIONS:
            block("operation_not_allowed", f"Step {number} uses '{operation}', which is not an allowed operation.")
            continue
        missing = [c for c in referenced_columns(raw) if c not in columns]
        if missing:
            block("unknown_column", f"Step {number} names column(s) that do not exist: {', '.join(missing)}.")
            continue
        outside = [c for c in referenced_columns(raw) if c not in target]
        if outside:
            block(
                "off_target",
                f"Step {number} touches {', '.join(outside)}, which the finding is not about.",
            )
            continue
        try:
            step = STEP.validate_python(raw)
        except ValidationError as exc:
            first = exc.errors()[0]
            where = ".".join(str(p) for p in first.get("loc", ())[1:]) or "step"
            block("invalid_parameters", f"Step {number} has invalid parameters ({where}: {first.get('msg')}).")
            continue
        problem = type_problem(step, types)
        if problem:
            block("wrong_column_type", f"Step {number}: {problem}.")
            continue
        invented = new_values(step, frame)
        if invented:
            shown = ", ".join(f"'{clean_text(v, 40)}'" for v in invented[:3])
            block("invented_value", f"Step {number} would write new values not found in the data: {shown}.")
            continue
        parsed.append(step)
    if verdict.blocks:
        return verdict

    try:
        verdict.previews = [preview for preview, _ in run_steps(frame, parsed)]
    except AppError as exc:
        return block("not_executable", f"The steps cannot run on this data: {exc}")
    verdict.steps = parsed
    if not any(p.changes_anything for p in verdict.previews):
        return block("no_effect", "The steps would not change anything.")
    if len(frame) and verdict.rows_removed > len(frame) * MAX_ROW_REMOVAL_SHARE:
        return block(
            "removes_too_much",
            f"The steps would remove {verdict.rows_removed:,} of {len(frame):,} rows (more than half).",
        )
    return verdict
