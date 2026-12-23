"""Rule-based recommendations (A3): from findings to proposed cleaning steps.

Each rule maps one kind of finding to steps from the operation registry (A2), a plain
explanation and the risks. The rules are deterministic and need no AI: they are the
fallback of the AI layer (A4) and the baseline it is evaluated against.

Findings come from three places:
  - failed quality checks of the report      (uniqueness, completeness, validity, consistency)
  - anomaly flags of the report              (reviewed by a person, never auto-fixed)
  - a scan of the data itself for formatting problems the checks do not cover:
    stray spaces, spelling variants (case), mixed date formats and empty rows

Safety rules:
  1. A recommendation always points to a real finding with counted evidence.
  2. Every step list is validated against the registry and dry-run on the real data. If it
     cannot run it becomes a "review" recommendation; if it would change nothing it is dropped.
  3. No value is invented. Where no operation can know the right value (a wrong total, an
     impossible quantity) the options are to empty the cell or to review it, never to guess.
  4. Steps are never built from partial evidence: if the report's evidence list was capped,
     value-specific steps are not offered.
  5. Nothing is applied here. The user previews and approves each recommendation (A2).

Order (priority): formatting first, then validity, then duplicates, then missing values,
then review-only items, so the cleaner a column is, the better later rules see it.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field

import pandas as pd
from pydantic import TypeAdapter, ValidationError

from app.core.errors import AppError
from app.schemas.common import ColumnType
from app.schemas.quality import CheckResult, CheckStatus
from app.schemas.recommendations import Alternative, FindingRef
from app.schemas.report import AnalysisReport
from app.schemas.transforms import Step
from app.services.profiling import DATE_FORMATS, missing_mask
from app.services.transforms import FALSE_WORDS, LABEL_TO_FORMAT, TRUE_WORDS, run_steps

MAX_BLANK_VALUES = 5  # distinct bad values we are willing to list as individual steps
MAX_ROWS = 10  # row numbers kept in a finding
MAX_EXAMPLES = 3
MIN_DATE_VALUES = 5  # fewer values say too little about a column's date formats
DATE_COVERAGE = 0.95  # share of values that must read as dates for a column to count as dates
FILL_LABEL = "unknown"
DECIMAL_COMMA = re.compile(r"^-?\d+,\d{1,2}$")

STEPS = TypeAdapter(list[Step])

# Rules, in the order the user should handle them (lower first).
PRIORITY = {
    "empty_rows": 10,
    "stray_whitespace": 20,
    "spelling_variants": 30,
    "mixed_date_formats": 40,
    "wrong_type": 50,
    "invalid_date": 52,
    "duplicate_rows": 60,
    "duplicate_key": 62,
    "missing_required": 70,
    "out_of_range": 80,
    "inconsistent_total": 90,
    "anomaly_review": 95,
}

# Date formats that differ only in the time of day belong to one family.
DATE_FAMILY = {
    "YYYY-MM-DD": "iso",
    "YYYY-MM-DD hh:mm:ss": "iso",
    "YYYY-MM-DDThh:mm:ss": "iso",
    "YYYY-MM-DD hh:mm": "iso",
    "DD.MM.YYYY": "dotted",
    "DD.MM.YYYY hh:mm": "dotted",
    "DD/MM/YYYY": "dmy-slash",
    "MM/DD/YYYY": "mdy-slash",
    "YYYY/MM/DD": "ymd-slash",
}


# ---------------------------------------------------------------- data classes


@dataclass
class Draft:
    """A recommendation before validation."""

    rule_id: str
    kind: str  # "fix" | "review"
    title: str
    explanation: str
    finding: FindingRef
    risks: list[str] = field(default_factory=list)
    steps: list[dict] = field(default_factory=list)
    alternatives: list[tuple[str, str, list[dict]]] = field(default_factory=list)  # label, text, steps
    meta: dict = field(default_factory=dict)

    @property
    def priority(self) -> int:
        return PRIORITY[self.rule_id]


@dataclass
class Built:
    """A validated recommendation, ready to store."""

    key: str
    rule_id: str
    priority: int
    kind: str
    title: str
    explanation: str
    risks: list[str]
    finding: FindingRef
    steps: list[Step]
    alternatives: list[Alternative]
    removes_data: bool
    cells_changed: int
    rows_removed: int


# ---------------------------------------------------------------- context


class Context:
    """The report and the data, prepared once for all rules."""

    def __init__(self, report: AnalysisReport, frame: pd.DataFrame) -> None:
        self.report = report
        self.frame = frame
        self.columns = [str(c) for c in frame.columns]
        self.types = {c.name: c.inferred_type for c in report.profile.columns}
        self.missing = {c: missing_mask(frame[c]) for c in self.columns}
        empty = pd.concat(self.missing.values(), axis=1).all(axis=1) if self.columns else pd.Series(dtype=bool)
        self.empty_rows = [int(i) + 1 for i in empty.index[empty]]
        self._norm: pd.DataFrame | None = None

    @property
    def norm(self) -> pd.DataFrame:
        """Trimmed text, with every kind of blank as ''; the same comparison the checks use."""
        if self._norm is None:
            self._norm = pd.DataFrame(
                {
                    c: self.frame[c].astype(str).str.strip().where(~self.missing[c], "")
                    for c in self.columns
                }
            )
        return self._norm

    def values(self, column: str) -> pd.Series:
        """Non-missing values of a column as trimmed text, keeping the row index."""
        return self.frame[column][~self.missing[column]].astype(str).str.strip()


# ---------------------------------------------------------------- small helpers


def plural(n: int, word: str) -> str:
    return f"{n:,} {word}{'' if n == 1 else 's'}"


def verb(n: int, one: str, many: str) -> str:
    """Pick the verb form that agrees with a count: verb(1, 'is', 'are')."""
    return one if n == 1 else many


def rows_phrase(rows: list[int], total: int) -> str:
    shown = ", ".join(str(r) for r in rows[:5])
    more = f" and {total - min(len(rows), 5)} more" if total > min(len(rows), 5) else ""
    return f"row {shown}{more}" if total == 1 else f"rows {shown}{more}"


def quote(value: str) -> str:
    return f"'{value}'"


def finding(
    kind: str, id_: str, columns: list[str], count: int, rows: list[int], examples: list[str]
) -> FindingRef:
    return FindingRef(
        kind=kind,  # type: ignore[arg-type]
        id=id_,
        columns=columns,
        count=count,
        rows=rows[:MAX_ROWS],
        examples=examples[:MAX_EXAMPLES],
    )


def distinct_values(check: CheckResult) -> dict[str, int]:
    """The distinct failing values of a check, with how often each appears in the evidence."""
    return dict(Counter(str(e.value) for e in check.evidence if e.value is not None))


def blank_step(column: str, value: str) -> dict:
    """Empty every cell that holds exactly this value (it then counts as missing)."""
    return {
        "operation": "replace_values",
        "column": column,
        "from_value": value,
        "to_value": "",
        "match_case": True,
    }


def rule_format(report: AnalysisReport, column: str) -> str | None:
    for rule in report.config.date_rules:
        if rule.column == column:
            return rule.format
    return None


def parses(values: pd.Series, label: str) -> pd.Series:
    return pd.to_datetime(values, format=LABEL_TO_FORMAT[label], errors="coerce").notna()


# ---------------------------------------------------------------- rules for failed checks


def rule_duplicate_rows(check: CheckResult, ctx: Context) -> Draft:
    rows = [e.row_number for e in check.evidence]
    n = check.failed_count
    return Draft(
        rule_id="duplicate_rows",
        kind="fix",
        title=f"Remove {plural(n, 'duplicate row')}",
        explanation=(
            f"{plural(n, 'row')} repeat an earlier row in every column ({rows_phrase(rows, n)}). "
            "Keeping the first copy of each removes the repeats and loses no information."
        ),
        risks=[
            "Rows are removed from the working copy (the original upload keeps them).",
            "If two real events happen to look identical, one of them is removed too: "
            "the preview lists every removed row.",
        ],
        finding=finding(
            "quality_check",
            check.check_id,
            ctx.columns,
            n,
            rows,
            [f"row {e.row_number}: {e.reason}" for e in check.evidence],
        ),
        steps=[{"operation": "remove_duplicates", "keep": "first"}],
    )


def key_conflicts(ctx: Context, column: str) -> tuple[int, list[str]]:
    """How many repeats of a key differ from the first row with that key, and in which columns."""
    norm = ctx.norm
    key = norm[column]
    present = key != ""
    repeat = present & key.duplicated(keep="first")
    if not repeat.any():
        return 0, []
    first_of = {value: index for index, value in key[present & ~repeat].items()}
    others = [c for c in ctx.columns if c != column]
    if not others:
        return 0, []
    firsts = norm.loc[[first_of[v] for v in key[repeat]], others].reset_index(drop=True)
    repeats = norm.loc[repeat, others].reset_index(drop=True)
    differs = firsts.ne(repeats)
    conflicting = differs.any(axis=1)
    columns = [c for c in others if differs.loc[conflicting, c].any()]
    return int(conflicting.sum()), columns


def rule_duplicate_key(check: CheckResult, ctx: Context) -> Draft | None:
    column = check.column
    if not column:
        return None
    n = check.failed_count
    conflicting, differing = key_conflicts(ctx, column)
    rows = [e.row_number for e in check.evidence]
    risks = [
        "Rows are removed from the working copy (the original upload keeps them).",
    ]
    if conflicting:
        risks.insert(
            0,
            f"{plural(conflicting, 'repeated row')} {verb(conflicting, 'differs', 'differ')} "
            "from the first row with the same "
            f"{column} in other columns ({', '.join(differing)}). Removing them discards those "
            "values: check whether they are corrections or different records.",
        )
        explanation = (
            f"{column} should be unique, but {plural(n, 'row')} "
            f"{verb(n, 'repeats', 'repeat')} a value that appears earlier "
            f"({rows_phrase(rows, n)}). {conflicting} of them "
            f"{verb(conflicting, 'disagrees', 'disagree')} with the first row, "
            "so this is more than a copy: decide which version is right."
        )
    else:
        explanation = (
            f"{column} should be unique, but {plural(n, 'row')} "
            f"{verb(n, 'repeats', 'repeat')} a value that appears earlier "
            f"({rows_phrase(rows, n)}). They match the first row in every other column, so they "
            "are plain copies."
        )
    return Draft(
        rule_id="duplicate_key",
        kind="fix",
        title=f"Remove {plural(n, 'row')} that repeat {column}",
        explanation=explanation,
        risks=risks,
        finding=finding(
            "quality_check",
            check.check_id,
            [column],
            n,
            rows,
            [f"row {e.row_number}: {e.reason}" for e in check.evidence],
        ),
        steps=[{"operation": "remove_duplicates", "columns": [column], "keep": "first"}],
        alternatives=[
            (
                "Keep the last row instead",
                f"Keeps the last row for each {column}, for example when later rows are corrections.",
                [{"operation": "remove_duplicates", "columns": [column], "keep": "last"}],
            )
        ],
        meta={"conflicting": conflicting, "column": column},
    )


def rule_missing_required(check: CheckResult, ctx: Context) -> Draft | None:
    column = check.column
    if not column:
        return None
    rows = [e.row_number for e in check.evidence]
    count = check.failed_count
    if ctx.empty_rows and not check.evidence_truncated:
        # Rows that are empty in every column are handled by "remove empty rows".
        rows = [r for r in rows if r not in set(ctx.empty_rows)]
        count = len(rows)
        if not count:
            return None
    column_type = ctx.types.get(column)
    textual = column_type in (ColumnType.CATEGORICAL, ColumnType.TEXT)
    flag = {"operation": "handle_missing", "column": column, "strategy": "flag"}
    drop = {"operation": "handle_missing", "column": column, "strategy": "drop_rows"}
    fill = {
        "operation": "handle_missing",
        "column": column,
        "strategy": "fill",
        "fill_value": FILL_LABEL,
    }
    flag_alt = (
        "Only mark the empty cells",
        f"Adds a true/false column {column}_missing and changes no values.",
        [flag],
    )
    drop_alt = (
        "Remove these rows",
        f"Removes the {plural(count, 'row')} where {column} is empty.",
        [drop],
    )
    if textual:
        steps, risks = [fill], [
            f"{quote(FILL_LABEL)} is a placeholder, not a real value: later counts will show it as "
            "its own group.",
            "Nothing is guessed: every empty cell gets the same label.",
        ]
        explanation = (
            f"{column} is required, but {plural(count, 'cell')} {verb(count, 'is', 'are')} empty "
            f"({rows_phrase(rows, count)}). "
            f"The file cannot say what belongs there, so the honest options are to label them "
            f"{quote(FILL_LABEL)}, to mark them, or to remove the rows."
        )
        alternatives = [flag_alt, drop_alt]
        title = f"Label {plural(count, 'empty cell')} in {column} as {quote(FILL_LABEL)}"
    else:
        steps, risks = [flag], [
            "Marking changes no values, so the 'required' check keeps failing until you decide "
            "what to do with these rows.",
        ]
        explanation = (
            f"{column} is required, but {plural(count, 'cell')} {verb(count, 'is', 'are')} empty "
            f"({rows_phrase(rows, count)}). "
            "A fixed placeholder would distort a column of "
            f"{(column_type.value if column_type else 'this kind of')} values, so the safe first step is "
            "to mark the rows and decide afterwards."
        )
        alternatives = [drop_alt]
        title = f"Mark {plural(count, 'empty cell')} in {column}"
    kind = "fix"
    if f"{column}_missing" in ctx.frame.columns:  # marked by an earlier step; do not mark twice
        alternatives = [a for a in alternatives if a is not flag_alt]
        if not textual:
            kind, steps, alternatives = "review", [], []
            title = f"Decide about {plural(count, 'marked empty cell')} in {column}"
            risks = [f"The rows are already marked in {column}_missing."]
    return Draft(
        rule_id="missing_required",
        kind=kind,
        title=title,
        explanation=explanation,
        risks=risks,
        finding=finding(
            "quality_check", check.check_id, [column], count, rows, [f"row {r}: {column} is empty" for r in rows]
        ),
        steps=steps,
        alternatives=alternatives,
    )


def rule_out_of_range(check: CheckResult, ctx: Context) -> Draft | None:
    column = check.column
    if not column:
        return None
    n = check.failed_count
    rows = [e.row_number for e in check.evidence]
    ref = finding(
        "quality_check", check.check_id, [column], n, rows, [f"row {e.row_number}: {e.reason}" for e in check.evidence]
    )
    values = distinct_values(check)
    shown = ", ".join(quote(v) for v in list(values)[:MAX_BLANK_VALUES])
    explanation = (
        f"Rule: {check.rule}. {plural(n, 'value')} {verb(n, 'breaks', 'break')} it ({rows_phrase(rows, n)}: {shown}). "
        "No cleaning step can know the correct number."
    )
    if check.evidence_truncated or len(values) > MAX_BLANK_VALUES:
        return Draft(
            rule_id="out_of_range",
            kind="review",
            title=f"Review {plural(n, 'out-of-range value')} in {column}",
            explanation=explanation + " There are too many different values to list as individual steps.",
            risks=["Deciding the right value needs the original source."],
            finding=ref,
        )
    return Draft(
        rule_id="out_of_range",
        kind="fix",
        title=f"Empty {plural(n, 'out-of-range value')} in {column}",
        explanation=explanation
        + " The safest change is to empty the cell: it then counts as missing instead of distorting "
        "totals and averages, and the right value can be filled in from the source.",
        risks=[
            "The value is removed from the working copy (the original upload keeps it).",
            "If it is a typo (for example 500 typed as 5000), check the source: the right number is "
            "probably close.",
        ],
        finding=ref,
        steps=[blank_step(column, v) for v in values],
    )


def rule_invalid_date(check: CheckResult, ctx: Context) -> Draft | None:
    column = check.column
    if not column:
        return None
    n = check.failed_count
    rows = [e.row_number for e in check.evidence]
    ref = finding(
        "quality_check", check.check_id, [column], n, rows, [f"row {e.row_number}: {e.reason}" for e in check.evidence]
    )
    values = list(distinct_values(check))
    readable = [
        v for v in values if any(bool(parses(pd.Series([v]), label).iloc[0]) for _, label in DATE_FORMATS)
    ]
    unreadable = [v for v in values if v not in readable]
    wanted = rule_format(ctx.report, column)
    wanted_label = next((label for code, label in DATE_FORMATS if code == wanted), None) if wanted else None
    steps: list[dict] = []
    parts = []
    if readable and wanted_label:
        steps.append(
            {
                "operation": "standardize_dates",
                "column": column,
                "input_format": "auto",
                "output_format": wanted_label,
            }
        )
        count = len(readable)
        parts.append(
            f"{plural(count, 'value')} {verb(count, 'is a real date', 'are real dates')} "
            "in another format and can be rewritten"
        )
    if unreadable and not check.evidence_truncated and len(unreadable) <= MAX_BLANK_VALUES:
        steps += [blank_step(column, v) for v in unreadable]
        shown = ", ".join(quote(v) for v in unreadable)
        parts.append(f"{shown} cannot be read as a date at all, so the safe change is to empty the cell")
    elif unreadable:
        parts.append("some values cannot be read as a date and need review")
    explanation = (
        f"Rule: {check.rule}. {plural(n, 'value')} {verb(n, 'fails', 'fail')} it "
        f"({rows_phrase(rows, n)}): " + "; ".join(parts) + "."
    )
    if not steps:
        return Draft(
            rule_id="invalid_date",
            kind="review",
            title=f"Review {plural(n, 'invalid date')} in {column}",
            explanation=explanation,
            risks=["Deciding the right date needs the original source."],
            finding=ref,
        )
    risks = ["Day-first is assumed for dates like 03/04/2026 (3 April)."] if readable else []
    if any(s["operation"] == "replace_values" for s in steps):
        risks.append("Emptied dates are removed from the working copy (the original upload keeps them).")
    return Draft(
        rule_id="invalid_date",
        kind="fix",
        title=f"Fix {plural(n, 'invalid date')} in {column}",
        explanation=explanation,
        risks=risks,
        finding=ref,
        steps=steps,
    )


def rule_wrong_type(check: CheckResult, ctx: Context) -> Draft | None:
    column = check.column
    if not column or not check.evidence:
        return None
    n = check.failed_count
    rows = [e.row_number for e in check.evidence]
    ref = finding(
        "quality_check", check.check_id, [column], n, rows, [f"row {e.row_number}: {e.reason}" for e in check.evidence]
    )
    reason = check.evidence[0].reason
    values = list(distinct_values(check))
    steps: list[dict] = []
    notes: list[str] = []
    complete = not check.evidence_truncated

    if "is not a number" in reason:
        for v in values:
            if DECIMAL_COMMA.match(v):
                steps.append(
                    {
                        "operation": "replace_values",
                        "column": column,
                        "from_value": v,
                        "to_value": v.replace(",", "."),
                        "match_case": True,
                    }
                )
                notes.append(f"{quote(v)} uses a decimal comma and becomes {quote(v.replace(',', '.'))}")
            elif complete and len(values) <= MAX_BLANK_VALUES:
                steps.append(blank_step(column, v))
                notes.append(f"{quote(v)} is not a number, so the cell is emptied")
    elif "is not a date" in reason:
        match = re.search(r"format (.+?) used by", reason)
        label = match.group(1) if match else "YYYY-MM-DD"
        series_ok = [
            v for v in values if any(bool(parses(pd.Series([v]), name).iloc[0]) for _, name in DATE_FORMATS)
        ]
        if series_ok and label in LABEL_TO_FORMAT:
            steps.append(
                {"operation": "standardize_dates", "column": column, "input_format": "auto", "output_format": label}
            )
            count = len(series_ok)
            notes.append(
                f"{plural(count, 'value')} {verb(count, 'is a date', 'are dates')} "
                f"in another format and become {label}"
            )
        rest = [v for v in values if v not in series_ok]
        if rest and complete and len(rest) <= MAX_BLANK_VALUES:
            steps += [blank_step(column, v) for v in rest]
            notes.append(f"{', '.join(quote(v) for v in rest)} cannot be read as dates, so the cells are emptied")
    else:  # true/false column
        if values and all(v.lower() in TRUE_WORDS | FALSE_WORDS for v in values):
            steps.append({"operation": "convert_type", "column": column, "target": "boolean"})
            notes.append("the values are yes/no/1/0 style and are rewritten as true/false")
        elif complete and len(values) <= MAX_BLANK_VALUES:
            steps += [blank_step(column, v) for v in values]
            notes.append(f"{', '.join(quote(v) for v in values)} are not true/false, so the cells are emptied")

    explanation = f"{check.rule}, but {plural(n, 'value')} {verb(n, 'does', 'do')} not fit ({rows_phrase(rows, n)})"
    if not steps:
        return Draft(
            rule_id="wrong_type",
            kind="review",
            title=f"Review {plural(n, 'value')} of the wrong type in {column}",
            explanation=explanation + ". There is no safe automatic fix for them.",
            risks=["Deciding the right value needs the original source."],
            finding=ref,
        )
    risks = []
    if any(s["operation"] == "replace_values" and s["to_value"] == "" for s in steps):
        risks.append("Emptied values are removed from the working copy (the original upload keeps them).")
    if any(s["operation"] == "standardize_dates" for s in steps):
        risks.append("Day-first is assumed for dates like 03/04/2026 (3 April).")
    return Draft(
        rule_id="wrong_type",
        kind="fix",
        title=f"Fix {plural(n, 'value')} that {verb(n, 'does', 'do')} not fit {column}",
        explanation=explanation + ": " + "; ".join(notes) + ".",
        risks=risks,
        finding=ref,
        steps=steps,
    )


def rule_inconsistent_total(check: CheckResult, ctx: Context) -> Draft:
    n = check.failed_count
    rows = [e.row_number for e in check.evidence]
    return Draft(
        rule_id="inconsistent_total",
        kind="review",
        title=f"Check {plural(n, 'row')} where the figures do not agree",
        explanation=(
            f"Rule: {check.rule}. It fails in {rows_phrase(rows, n)}. The file cannot tell which "
            "number is wrong, and no cleaning step recalculates values, so someone needs to check "
            "the source."
        ),
        risks=[
            "Changing the total alone could hide a wrong quantity or price.",
            "Replacing a value everywhere it appears would also change correct rows with the same number.",
        ],
        finding=finding(
            "quality_check",
            check.check_id,
            [check.column] if check.column else [],
            n,
            rows,
            [f"row {e.row_number}: {e.reason}" for e in check.evidence],
        ),
    )


CHECK_RULES: dict[str, Callable[[CheckResult, Context], Draft | None]] = {
    "uniqueness.duplicate_rows": rule_duplicate_rows,
    "uniqueness.key": rule_duplicate_key,
    "completeness.required": rule_missing_required,
    "validity.range": rule_out_of_range,
    "validity.date": rule_invalid_date,
    "validity.type": rule_wrong_type,
    "consistency.product": rule_inconsistent_total,
}


# ---------------------------------------------------------------- anomaly flags (review only)

METHOD_NAMES = {"iqr": "IQR", "isolation_forest": "Isolation Forest"}


def anomaly_drafts(ctx: Context) -> list[Draft]:
    report = ctx.report
    covered = {
        (check.column, e.row_number)
        for check in report.quality_checks
        if check.status is CheckStatus.FAILED
        for e in check.evidence
    }
    by_column: dict[str | None, dict[int, list[str]]] = defaultdict(dict)
    truncated = False
    for result in report.anomalies:
        truncated = truncated or result.flags_truncated
        for flag in result.flags:
            if flag.column and (flag.column, flag.row_number) in covered:
                continue  # already reported as a rule violation
            method = METHOD_NAMES.get(result.method.value, result.method.value)
            by_column[flag.column].setdefault(flag.row_number, []).append(f"{method}: {flag.reason}")
    drafts = []
    for column, rows in by_column.items():
        n = len(rows)
        row_list = sorted(rows)
        where = f"in {column}" if column else "across several columns"
        examples = [f"row {r}: {rows[r][0]}" for r in row_list]
        methods = sorted({text.split(":")[0] for texts in rows.values() for text in texts})
        drafts.append(
            Draft(
                rule_id="anomaly_review",
                kind="review",
                title=f"Review {plural(n, 'unusual value' if column else 'unusual row')} {where}",
                explanation=(
                    f"{' and '.join(methods)} flagged {rows_phrase(row_list, n)} as unusual compared with the "
                    "rest of the data. Unusual does not mean wrong: a real but rare value is a finding, "
                    "not an error, and only someone who knows the data can tell the difference."
                    + (" More flags exist than are listed here." if truncated else "")
                ),
                risks=[
                    "Removing or changing a genuine rare value would hide real information and bias later analysis.",
                    "No cleaning step is suggested for the same reason.",
                ],
                finding=finding("anomaly", "anomaly", [column] if column else [], n, row_list, examples),
            )
        )
    return drafts


# ---------------------------------------------------------------- data scan (formatting problems)


def scan_empty_rows(ctx: Context) -> list[Draft]:
    rows = ctx.empty_rows
    if not rows:
        return []
    n = len(rows)
    return [
        Draft(
            rule_id="empty_rows",
            kind="fix",
            title=f"Remove {plural(n, 'empty row')}",
            explanation=(
                f"{plural(n, 'row')} {verb(n, 'has', 'have')} no value in any column "
                f"({rows_phrase(rows, n)}). They carry "
                "no information and count as missing values in every required column."
            ),
            risks=["Row numbers after the removed rows shift up by one each."],
            finding=finding("data_scan", "scan.empty_rows", ctx.columns, n, rows, [f"row {r} is empty" for r in rows]),
            steps=[{"operation": "remove_empty_rows"}],
        )
    ]


def scan_whitespace(ctx: Context) -> list[Draft]:
    columns, rows, examples, cells = [], set(), [], 0
    for column in ctx.columns:
        values = ctx.frame[column].dropna().astype(str)
        if values.empty:
            continue
        cleaned = values.str.replace(r"\s+", " ", regex=True).str.strip()
        changed = values.index[cleaned.ne(values)]
        if len(changed) == 0:
            continue
        columns.append(column)
        cells += len(changed)
        rows.update(int(i) + 1 for i in changed)
        first = changed[0]
        examples.append(f"row {int(first) + 1} {column}: {values[first]!r} → {cleaned[first]!r}")
    if not columns:
        return []
    row_list = sorted(rows)
    return [
        Draft(
            rule_id="stray_whitespace",
            kind="fix",
            title=f"Trim spaces in {plural(cells, 'cell')} ({', '.join(columns[:4])}{'…' if len(columns) > 4 else ''})",
            explanation=(
                f"{plural(cells, 'cell')} {verb(cells, 'starts', 'start')} or {verb(cells, 'ends', 'end')} "
                "with spaces, or contain repeated spaces "
                f"({rows_phrase(row_list, len(row_list))}). Values that look the same then differ for "
                "counting, grouping and matching."
            ),
            risks=["Only spaces change: the visible text stays the same."],
            finding=finding("data_scan", "scan.whitespace", columns, cells, row_list, examples),
            steps=[{"operation": "trim_whitespace", "columns": columns[:500], "collapse_inner": True}],
        )
    ]


def scan_spelling_variants(ctx: Context) -> list[Draft]:
    drafts = []
    for column in ctx.columns:
        if ctx.types.get(column) is not ColumnType.CATEGORICAL:
            continue
        counts = ctx.values(column).value_counts()
        groups: dict[str, list[tuple[str, int]]] = defaultdict(list)
        for spelling, count in counts.items():
            groups[str(spelling).casefold()].append((str(spelling), int(count)))
        mapping: dict[str, str] = {}
        cells = 0
        examples = []
        for spellings in groups.values():
            if len(spellings) < 2:
                continue
            spellings.sort(key=lambda item: (-item[1], item[0]))
            canonical = spellings[0][0]
            for spelling, count in spellings[1:]:
                mapping[spelling] = canonical
                cells += count
                examples.append(f"{spelling!r} → {canonical!r} ({plural(count, 'cell')})")
        if not mapping or len(mapping) > 500:
            continue
        values = ctx.values(column)
        rows = [int(i) + 1 for i in values.index[values.isin(list(mapping))]]
        drafts.append(
            Draft(
                rule_id="spelling_variants",
                kind="fix",
                title=f"Unify {plural(len(mapping), 'spelling variant')} in {column}",
                explanation=(
                    f"{column} writes the same category in different ways, differing only in upper and "
                    f"lower case: {'; '.join(examples[:3])}. Each variant is changed to the most common spelling."
                ),
                risks=[
                    "The most common spelling is chosen, which may not be the one you prefer: the preview "
                    "shows every change.",
                    "Acronyms such as 'USA' versus 'Usa' are treated as variants too.",
                ],
                finding=finding("data_scan", "scan.spelling_variants", [column], cells, rows, examples),
                steps=[
                    {
                        "operation": "map_categories",
                        "column": column,
                        "mapping": mapping,
                        "ignore_case": False,
                    }
                ],
            )
        )
    return drafts


def scan_mixed_dates(ctx: Context) -> list[Draft]:
    drafts = []
    labels = [label for _, label in DATE_FORMATS]
    for column in ctx.columns:
        if ctx.types.get(column) in (ColumnType.NUMERIC, ColumnType.BOOLEAN, ColumnType.EMPTY):
            continue
        values = ctx.values(column)
        if len(values) < MIN_DATE_VALUES:
            continue
        ok = {label: parses(values, label) for label in labels}
        covered = pd.concat(ok.values(), axis=1).any(axis=1)
        if covered.mean() < DATE_COVERAGE:
            continue
        order = sorted(labels, key=lambda lab: (-int(ok[lab].sum()), labels.index(lab)))
        assigned = pd.Series(None, index=values.index, dtype=object)
        for label in order:
            assigned[ok[label] & assigned.isna()] = label
        counts = assigned.value_counts()
        if len({DATE_FAMILY[label] for label in counts.index}) < 2:
            continue  # only the time of day differs: not a real mix
        main = str(counts.index[0])
        minor = values[assigned.notna() & (assigned != main)]
        rows = [int(i) + 1 for i in minor.index]
        usage = ", ".join(f"{label} ({count})" for label, count in counts.items())
        examples = [f"row {int(i) + 1}: {v!r} is {assigned[i]}" for i, v in minor.head(MAX_EXAMPLES).items()]
        risks = ["Every date is rewritten in one format; the preview shows each change."]
        if "DD/MM/YYYY" in counts.index:
            slash = values[assigned == "DD/MM/YYYY"]
            swapped = pd.to_datetime(slash, format="%m/%d/%Y", errors="coerce")
            straight = pd.to_datetime(slash, format="%d/%m/%Y", errors="coerce")
            if int((swapped.notna() & (swapped != straight)).sum()):
                risks.append("Some dates like 03/04/2026 could be 3 April or 4 March: they are read day-first.")
        drafts.append(
            Draft(
                rule_id="mixed_date_formats",
                kind="fix",
                title=f"Write all dates in {column} as {main}",
                explanation=(
                    f"{column} holds dates in {len(counts)} different formats: {usage}. Mixed formats "
                    "sort and compare wrongly as text."
                ),
                risks=risks,
                finding=finding("data_scan", "scan.mixed_date_formats", [column], len(minor), rows, examples),
                steps=[
                    {
                        "operation": "standardize_dates",
                        "column": column,
                        "input_format": "auto",
                        "output_format": main,
                    }
                ],
            )
        )
    return drafts


SCANS: list[Callable[[Context], list[Draft]]] = [
    scan_empty_rows,
    scan_whitespace,
    scan_spelling_variants,
    scan_mixed_dates,
]


# ---------------------------------------------------------------- putting it together


def step_keys(steps: list[dict]) -> set[tuple[str, str | None]]:
    """(operation, column) pairs; a step on several columns counts once per column."""
    keys: set[tuple[str, str | None]] = set()
    for step in steps:
        columns = step.get("columns") or [step.get("column")]
        keys.update((step["operation"], c) for c in columns)
    return keys


def collect(report: AnalysisReport, frame: pd.DataFrame) -> list[Draft]:
    """All drafts for a report, with duplicates between rules removed, in priority order."""
    ctx = Context(report, frame)
    drafts: list[Draft] = []
    for check in report.quality_checks:
        rule = CHECK_RULES.get(check.check_id)
        if check.status is CheckStatus.FAILED and rule:
            draft = rule(check, ctx)
            if draft:
                drafts.append(draft)
    drafts += anomaly_drafts(ctx)
    for scan in SCANS:
        drafts += scan(ctx)

    # A key that repeats only exact copies is fixed by removing duplicate rows already.
    has_dupe_rows = any(d.rule_id == "duplicate_rows" for d in drafts)
    drafts = [
        d for d in drafts if not (d.rule_id == "duplicate_key" and has_dupe_rows and d.meta["conflicting"] == 0)
    ]
    # A formatting scan finding is dropped when a failed check already proposes the same step.
    from_checks = set().union(*(step_keys(d.steps) for d in drafts if d.finding.kind != "data_scan"))
    drafts = [
        d
        for d in drafts
        if d.finding.kind != "data_scan" or not step_keys(d.steps) <= from_checks
    ]
    return sorted(drafts, key=lambda d: (d.priority, d.title))


def dry_run(ctx_frame: pd.DataFrame, steps: list[dict]) -> tuple[list[Step], list] | None:
    """Validate the steps against the registry and run them on the data; None if they cannot."""
    try:
        parsed = STEPS.validate_python(steps)
        previews = [preview for preview, _ in run_steps(ctx_frame, parsed)]
    except (ValidationError, AppError):
        return None
    return parsed, previews


def build(report: AnalysisReport, frame: pd.DataFrame) -> list[Built]:
    """Validated recommendations for a report on its data."""
    built: list[Built] = []
    seen: Counter[str] = Counter()
    for draft in collect(report, frame):
        steps: list[Step] = []
        removes_data = False
        cells_changed = rows_removed = 0
        kind, risks = draft.kind, list(draft.risks)

        if draft.kind == "fix":
            result = dry_run(frame, draft.steps)
            if result is None:
                kind = "review"  # the steps could not run: hand the finding to a person instead
                risks.append("No safe automatic step could be built for this finding.")
            else:
                steps, previews = result
                if not any(p.changes_anything for p in previews):
                    continue  # nothing to do
                removes_data = any(p.removes_data for p in previews)
                cells_changed = sum(p.cells_changed for p in previews)
                rows_removed = sum(p.rows_removed for p in previews)

        alternatives: list[Alternative] = []
        for label, text, alt_steps in draft.alternatives if kind == "fix" else []:
            alt = dry_run(frame, alt_steps)
            if alt is None or not any(p.changes_anything for p in alt[1]):
                continue
            alternatives.append(
                Alternative(
                    label=label,
                    description=text,
                    steps=alt[0],
                    removes_data=any(p.removes_data for p in alt[1]),
                )
            )

        columns = ":".join(draft.finding.columns[:3]) or "-"
        base = f"{draft.rule_id}:{columns}"
        seen[base] += 1
        built.append(
            Built(
                key=f"{base}:{seen[base]}"[:160],
                rule_id=draft.rule_id,
                priority=draft.priority,
                kind=kind,
                title=draft.title[:255],
                explanation=draft.explanation,
                risks=risks,
                finding=draft.finding,
                steps=steps,
                alternatives=alternatives,
                removes_data=removes_data,
                cells_changed=cells_changed,
                rows_removed=rows_removed,
            )
        )
    return built
