"""Builds the AnalysisReport from a parsed dataset.

Phase 3: dataset information. Phase 4: profile. Phase 5: quality checks.
Phase 6: possible anomalies (kept separate from the quality checks).
"""

import time
from datetime import datetime, timezone
from uuid import uuid4

from app.core.config import Settings
from app.schemas.analysis_config import AnalysisConfig
from app.schemas.quality import CheckResult, CheckStatus
from app.schemas.report import AnalysisReport, ReportSummary
from app.services.anomalies import run_anomaly_detection
from app.services.profiling import profile_dataset
from app.services.quality import run_quality_checks
from app.services.uploads import ParsedDataset


def summarize(quality_checks: list[CheckResult], anomaly_flag_count: int = 0) -> ReportSummary:
    """Counts only. Deliberately no overall 0–100 score (Phase 5.6): a single number
    would hide which rules failed and would need a weighting nobody has justified."""
    by_status = {status: 0 for status in CheckStatus}
    for check in quality_checks:
        by_status[check.status] += 1
    return ReportSummary(
        checks_run=by_status[CheckStatus.PASSED] + by_status[CheckStatus.FAILED],
        checks_failed=by_status[CheckStatus.FAILED],
        checks_skipped=by_status[CheckStatus.SKIPPED],
        quality_issue_count=sum(check.failed_count for check in quality_checks),
        anomaly_flag_count=anomaly_flag_count,
    )


def build_report(
    dataset: ParsedDataset, config: AnalysisConfig, started: float, settings: Settings
) -> AnalysisReport:
    """`started` is a time.perf_counter() value taken when the request began."""
    profile = profile_dataset(dataset.frame)
    quality_checks = run_quality_checks(
        dataset.frame, config, profile, max_evidence=settings.max_evidence_items
    )
    anomalies = run_anomaly_detection(
        dataset.frame, config, profile, max_flags=settings.max_evidence_items
    )

    return AnalysisReport(
        report_id=uuid4(),
        created_at=datetime.now(timezone.utc),
        dataset=dataset.info,
        config=config,
        profile=profile,
        quality_checks=quality_checks,
        anomalies=anomalies,
        summary=summarize(quality_checks, sum(result.flag_count for result in anomalies)),
        processing_time_ms=round((time.perf_counter() - started) * 1000, 1),
    )
