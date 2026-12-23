"""Numeric anomaly detection (Phase 6).

Anomaly flags are NOT rule violations. A rule violation breaks a rule someone stated
(Phase 5). An anomaly flag only says "this value is unusual compared with the rest of
its column" – it may be an error, or a real but rare value. Every result therefore
carries the note "Possible anomalies for review" and is kept apart from
quality_checks in the report and in the summary.

Methods (each column on its own, so the two methods can be compared directly):

  iqr               (6.1, always on) Tukey's fences. With Q1/Q3 the 25th/75th percentiles
                    and IQR = Q3 - Q1, a value is flagged when it is below
                    Q1 - k*IQR or above Q3 + k*IQR (k = iqr_multiplier, default 1.5).
                    Quartiles hardly move when a few extreme values are added, which is
                    why this baseline is used instead of mean +/- standard deviations.

  isolation_forest  (6.2, optional) scikit-learn's IsolationForest. Random trees split the
                    values; unusual values are isolated in fewer splits. The share of
                    values to flag is set by `isolation_forest_contamination`, and
                    `random_state` is fixed so results are reproducible.

Columns: config.anomaly.columns, or every column profiled as numeric (identifiers,
dates and text are never scanned). Columns that cannot be scanned are listed in
parameters["skipped_columns"] with the reason.
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from app.schemas.analysis_config import AnalysisConfig, AnomalySettings
from app.schemas.anomalies import AnomalyFlag, AnomalyMethod, AnomalyResult
from app.schemas.common import ColumnType
from app.schemas.profile import DatasetProfile
from app.services.profiling import missing_mask, parse_numbers
from app.services.quality import fmt, record_id_column

MIN_VALUES_IQR = 5  # quartiles of fewer values say little
MIN_VALUES_FOREST = 10  # a forest needs enough values to tell usual from unusual
N_ESTIMATORS = 100  # trees in the forest (scikit-learn default)
DECIMALS = 6


def r(value: float) -> float:
    return round(float(value), DECIMALS)


class AnomalyContext:
    def __init__(self, frame: pd.DataFrame, config: AnalysisConfig, profile: DatasetProfile) -> None:
        self.frame = frame
        id_column = record_id_column(config, profile)
        self.record_ids: pd.Series | None = None
        if id_column in frame.columns:
            missing = missing_mask(frame[id_column])
            self.record_ids = frame[id_column][~missing].astype(str).str.strip()

    def numbers(self, column: str) -> pd.Series:
        """The numeric values of a column, indexed by row (missing/non-numeric left out)."""
        values = self.frame[column][~missing_mask(self.frame[column])].astype(str).str.strip()
        return parse_numbers(values).dropna().astype(float)

    def record_id(self, index: int) -> str | None:
        if self.record_ids is None or index not in self.record_ids.index:
            return None
        return str(self.record_ids[index])


def select_columns(
    settings: AnomalySettings, profile: DatasetProfile
) -> tuple[list[str], dict[str, str]]:
    """Columns to scan, and the requested ones that cannot be scanned (with reasons)."""
    types = {column.name: column.inferred_type for column in profile.columns}
    if settings.columns is None:
        return [name for name, kind in types.items() if kind is ColumnType.NUMERIC], {}
    selected, skipped = [], {}
    for name in settings.columns:
        if name not in types:
            skipped[name] = "not in the file"
        elif types[name] is not ColumnType.NUMERIC:
            skipped[name] = f"not a numeric column (profiled as {types[name].value})"
        else:
            selected.append(name)
    return selected, skipped


def _finish(
    method: AnomalyMethod,
    checked: list[str],
    parameters: dict[str, Any],
    skipped: dict[str, str],
    flags: list[AnomalyFlag],
    max_flags: int,
) -> AnomalyResult:
    if skipped:
        parameters["skipped_columns"] = skipped
    flags.sort(key=lambda flag: (flag.row_number, flag.column or ""))
    return AnomalyResult(
        method=method,
        columns_checked=checked,
        parameters=parameters,
        flag_count=len(flags),
        flags=flags[:max_flags],
        flags_truncated=len(flags) > max_flags,
    )


# ---------------------------------------------------------------- 6.1 IQR baseline


def detect_iqr(
    ctx: AnomalyContext,
    columns: list[str],
    skipped: dict[str, str],
    multiplier: float,
    max_flags: int,
) -> AnomalyResult:
    skipped = dict(skipped)
    checked: list[str] = []
    fences: dict[str, dict[str, float]] = {}
    flags: list[AnomalyFlag] = []

    for column in columns:
        numbers = ctx.numbers(column)
        if len(numbers) < MIN_VALUES_IQR:
            skipped[column] = f"fewer than {MIN_VALUES_IQR} numeric values"
            continue
        q1, q3 = numbers.quantile(0.25), numbers.quantile(0.75)
        iqr = q3 - q1
        if iqr == 0:
            skipped[column] = (
                "no spread: at least half of the values are identical (IQR = 0), "
                "so every other value would be flagged"
            )
            continue
        lower, upper = q1 - multiplier * iqr, q3 + multiplier * iqr
        checked.append(column)
        fences[column] = {"q1": r(q1), "q3": r(q3), "iqr": r(iqr), "lower": r(lower), "upper": r(upper)}

        for index, value in numbers[(numbers < lower) | (numbers > upper)].items():
            if value > upper:
                reason = (
                    f"{fmt(value)} is above the upper fence {fmt(r(upper))} "
                    f"(Q3 {fmt(r(q3))} + {multiplier:g} × IQR {fmt(r(iqr))})"
                )
            else:
                reason = (
                    f"{fmt(value)} is below the lower fence {fmt(r(lower))} "
                    f"(Q1 {fmt(r(q1))} − {multiplier:g} × IQR {fmt(r(iqr))})"
                )
            flags.append(
                AnomalyFlag(
                    row_number=int(index) + 1,
                    record_id=ctx.record_id(int(index)),
                    column=column,
                    value=r(value),
                    reason=reason,
                    lower_bound=r(lower),
                    upper_bound=r(upper),
                )
            )

    parameters: dict[str, Any] = {"iqr_multiplier": multiplier, "fences": fences}
    return _finish(AnomalyMethod.IQR, checked, parameters, skipped, flags, max_flags)


# ---------------------------------------------------------------- 6.2 Isolation Forest


def detect_isolation_forest(
    ctx: AnomalyContext,
    columns: list[str],
    skipped: dict[str, str],
    settings: AnomalySettings,
    max_flags: int,
) -> AnomalyResult:
    # Imported here so the API starts quickly when the forest is not used.
    from sklearn.ensemble import IsolationForest

    skipped = dict(skipped)
    checked: list[str] = []
    flags: list[AnomalyFlag] = []
    share = settings.isolation_forest_contamination

    for column in columns:
        numbers = ctx.numbers(column)
        if len(numbers) < MIN_VALUES_FOREST:
            skipped[column] = f"fewer than {MIN_VALUES_FOREST} numeric values"
            continue
        if numbers.nunique() == 1:
            skipped[column] = "all values are identical"
            continue
        values = numbers.to_numpy().reshape(-1, 1)
        model = IsolationForest(
            n_estimators=N_ESTIMATORS,
            contamination=share,
            random_state=settings.random_state,
        ).fit(values)
        is_anomaly = model.predict(values) == -1
        # score_samples: lower = more unusual. Negated so that higher = more unusual (about 0.3–0.8).
        scores = -model.score_samples(values)
        checked.append(column)

        for position in is_anomaly.nonzero()[0]:
            index = int(numbers.index[position])
            value, score = float(numbers.iloc[position]), float(scores[position])
            flags.append(
                AnomalyFlag(
                    row_number=index + 1,
                    record_id=ctx.record_id(index),
                    column=column,
                    value=r(value),
                    reason=(
                        f"{fmt(value)} is among the {share:.0%} most isolated values of "
                        f"{column} (anomaly score {score:.3f})"
                    ),
                    score=round(score, 4),
                )
            )

    parameters: dict[str, Any] = {
        "contamination": share,
        "n_estimators": N_ESTIMATORS,
        "random_state": settings.random_state,
    }
    return _finish(AnomalyMethod.ISOLATION_FOREST, checked, parameters, skipped, flags, max_flags)


# ---------------------------------------------------------------- all methods


def run_anomaly_detection(
    frame: pd.DataFrame,
    config: AnalysisConfig,
    profile: DatasetProfile,
    max_flags: int = 100,
) -> list[AnomalyResult]:
    """IQR always; Isolation Forest when config.anomaly.use_isolation_forest is true."""
    settings = config.anomaly
    ctx = AnomalyContext(frame, config, profile)
    columns, skipped = select_columns(settings, profile)

    results = [detect_iqr(ctx, columns, skipped, settings.iqr_multiplier, max_flags)]
    if settings.use_isolation_forest:
        results.append(detect_isolation_forest(ctx, columns, skipped, settings, max_flags))
    return results
