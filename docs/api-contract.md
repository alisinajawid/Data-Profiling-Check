# API Contract (Phase 2.4)

This document fixes the request and response formats between the Next.js frontend
and the FastAPI backend before the features are built. The source of truth is the
Pydantic models in `backend/app/schemas/`; `frontend/src/lib/types.ts` mirrors them.
Full JSON examples are in `docs/examples/` and are checked by `backend/tests/test_schemas.py`.

Base URL: `http://localhost:8000/api` locally (set with `NEXT_PUBLIC_API_BASE_URL`).
Interactive docs: `http://localhost:8000/docs` while the backend runs.

## Conventions

- JSON field names are `snake_case`.
- `row_number` is **1-based and counts data rows only** (the header is not counted).
- `record_id` is the value of the configured `record_id_column` for that row, or `null`.
  The evaluation matches findings to `ground_truth.csv` by `record_id`, issue type and column.
- Timestamps are ISO 8601 in UTC, e.g. `2026-11-29T12:00:00Z`.
- Every response carries an `X-Request-ID` header. Error bodies repeat it as `request_id`,
  so a problem the user reports can be found in the server logs.
- Rule violations (`quality_checks`) and statistical flags (`anomalies`) are always separate.
- There is no overall 0–100 quality score.

## Endpoints

| Method | Path | Purpose | Phase | Status |
|---|---|---|---|---|
| GET | `/api/health` | Liveness check | 2.3 | ✅ built |
| POST | `/api/analyses` | Upload a file and run the analysis; returns `AnalysisReport` | 3–6 | ✅ upload (Phase 3); analysis parts in 4–6 |
| GET | `/api/reports` | List saved reports (`ReportListResponse`) | 7 | planned |
| GET | `/api/reports/{report_id}` | Reopen one saved report (`AnalysisReport`) | 7 | planned |

### Why upload and analysis are one request

Raw files must not be kept (Phase 1.4). If upload and analysis were two calls, the server
would have to store the file between them. With one call, the file is read, analysed and
deleted within the same request, and only the report is kept.

### `GET /api/health` → 200 `HealthResponse`

```json
{ "status": "ok", "service": "Data Quality Assessment API", "version": "0.1.0", "environment": "development" }
```

### `POST /api/analyses` → 201 `AnalysisReport`

Request: `multipart/form-data`

| Field | Type | Required | Notes |
|---|---|---|---|
| `file` | file | yes | `.csv` or `.xlsx`, at most `MAX_UPLOAD_MB` (default 10 MB) |
| `config` | string (JSON of `AnalysisConfig`) | no | Missing means default rules: profile, duplicate rows and IQR on all numeric columns |

`AnalysisConfig` example: [`examples/analysis_config.json`](examples/analysis_config.json)

| Field | Quality dimension | Meaning |
|---|---|---|
| `record_id_column` | — | Column whose value is reported as `record_id` |
| `required_columns` | completeness | Blank values in these columns are violations |
| `key_columns` | uniqueness | Values in each of these columns must be unique |
| `check_duplicate_rows` | uniqueness | Flag rows that are fully identical |
| `range_rules` | validity | `{column, min, max}` numeric bounds (inclusive) |
| `type_rules` | validity | `{column, expected_type}` |
| `date_rules` | validity | `{column, format}` – values must parse as dates |
| `consistency_rules` | consistency | `{name, total_column, factor_columns, tolerance}` – total ≈ product of factors |
| `anomaly` | anomalies | IQR multiplier, columns, optional Isolation Forest settings |
| `sheet_name` | — | Excel only; default is the first sheet |

Response example: [`examples/analysis_report.json`](examples/analysis_report.json). Structure:

```
AnalysisReport
├── report_id, created_at, processing_time_ms
├── dataset          DatasetInfo       file name, format, size, rows, columns
├── config           AnalysisConfig    the exact rules used (makes a run repeatable)
├── profile          DatasetProfile    summary (missing cells, type counts) + per column: type + reason, missing, distinct, numeric stats, samples
├── quality_checks[] CheckResult       one per check: dimension, rule, status, counts, evidence[]
├── anomalies[]      AnomalyResult     one per method: parameters, flags[] (+ review note)
└── summary          ReportSummary     counts only
```

`CheckResult.status` is `passed`, `failed` or `skipped` (e.g. the configured column is not
in the file; `message` says why). Evidence lists are capped; `evidence_truncated: true`
means `failed_count` is larger than the number of evidence items returned.

#### How uploads are handled (Phase 3)

1. `config` is parsed and validated first (`invalid_config`).
2. The extension must be `.csv` or `.xlsx`; `.xls` gets a "save as .xlsx" hint (`unsupported_file_type`).
3. Requests larger than the limit are refused before they are fully received (`file_too_large`).
4. The file is copied in 1 MB chunks to a private temp file with a random name; the
   user's file name is only shown, never used as a path. The temp file is deleted in a
   `finally` block, so also after errors. Leftovers older than one hour are removed at startup.
5. The content must match the extension: CSV must be text (UTF-8 or Windows-1251, delimiter
   `,` `;` tab or `|` detected automatically); `.xlsx` must be a real workbook and may not
   unpack to more than `MAX_XLSX_UNCOMPRESSED_MB` (protects against "zip bombs").
6. The first row is the header. Repeated column names are rejected; blank header cells get
   `column_<n>`; fully empty columns and trailing empty rows are dropped.
7. All values are read as text. Only empty cells count as missing; `"NA"` or `"null"` stay text.

#### Profiling (Phase 4)

`profile.row_count` / `column_count` describe the parsed data. For each column:

- `missing_count` counts empty cells **and cells containing only spaces**.
- `distinct_count` counts different non-missing values (after trimming spaces).
- `inferred_type` is decided by these rules, first match wins (thresholds in
  `backend/app/services/profiling.py`):

| Order | Type | Rule |
|---|---|---|
| 1 | `empty` | no non-missing values |
| 2 | `boolean` | every value is true/false or yes/no |
| 3 | `identifier` | ≥ 95% numbers, whole numbers, ≥ 95% unique, and the name contains `id`/`uuid`/`guid` |
| 4 | `numeric` | ≥ 95% of values are numbers |
| 5 | `date` | ≥ 95% of values are dates in one format (day-first preferred when ambiguous) |
| 6 | `identifier` | ≥ 95% unique, no spaces, and either the name suggests an id or ≥ 5 values that are not mostly numbers |
| 7 | `categorical` | ≤ 20 different values and each repeats on average (distinct/rows ≤ 0.5) |
| 8 | `text` | anything else (the reason says when values were mostly but not enough numbers) |

- `type_reason` explains the decision, e.g. `"50 of 51 values (98%) are dates in the format YYYY-MM-DD."`
- `numeric_stats` (numeric columns only; `null` otherwise, including numeric identifiers):
  `count` (numeric values used — missing and non-numeric values are left out), `min`, `max`,
  `mean`, `median`, `std` (sample standard deviation, n − 1; `null` for one value),
  `q1`, `q3` (25th/75th percentile, linear interpolation as in Excel `QUARTILE.INC`).
  Rounded to 6 decimal places.

Dataset-level summary in `profile`:

- `missing_cell_count` / `missing_cell_ratio` — missing cells in the whole table
  (ratio = count / (rows × columns), rounded to 4 decimals).
- `type_counts` — how many columns have each type, e.g. `{"numeric": 3, "date": 1, …}`.

Example for `quality_records.csv` (full report in `examples/analysis_report.json`):

```json
{ "row_count": 51, "column_count": 6, "missing_cell_count": 1, "missing_cell_ratio": 0.0033,
  "type_counts": { "identifier": 1, "categorical": 1, "numeric": 3, "date": 1 },
  "columns": [ { "name": "quantity", "inferred_type": "numeric",
    "type_reason": "51 of 51 values (100%) are numbers.", "missing_count": 0, "missing_ratio": 0.0,
    "distinct_count": 11, "numeric_stats": { "count": 51, "min": 1.0, "max": 5000.0,
    "mean": 103.568627, "median": 6.0, "std": 699.355339, "q1": 4.0, "q3": 7.5 },
    "sample_values": ["1", "3", "5", "6", "4"] }, "…" ] }
```

#### Quality checks (Phase 5)

Each entry in `quality_checks` is one check. Checks are listed by dimension:

| `check_id` | Dimension | Runs when | Fails a row/value when |
|---|---|---|---|
| `completeness.required` | completeness | per `required_columns` entry | the cell is blank (or only spaces) |
| `uniqueness.key` | uniqueness | per `key_columns` entry | the value repeats an earlier row (first occurrence passes; blanks not compared) |
| `uniqueness.duplicate_rows` | uniqueness | `check_duplicate_rows` (default **on**) | the row equals an earlier row in every column (after trimming); empty rows ignored |
| `validity.range` | validity | per `range_rules` entry | the number is below `min` or above `max` (inclusive bounds; non-numbers are left to the type check) |
| `validity.type` | validity | per `type_rules` entry, **and automatically** for every column profiled as numeric/date/boolean without its own type or date rule | the value does not have that type (dates: the format used by most of the column) |
| `validity.date` | validity | per `date_rules` entry | the value cannot be parsed with `format` (or with any common format if none is given) |
| `consistency.product` | consistency | per `consistency_rules` entry | \|total − product of factors\| > `tolerance`; rows with a missing or non-numeric value are not checked |

- `status`: `failed` (≥ 1 failure), `passed`, or `skipped` (e.g. the column is not in the file — `message` says why).
- `evaluated_count`: rows or values the check looked at; `failed_count`: how many failed.
- `evidence`: one item per failure — `row_number`, `record_id`, `column`, `value`, `reason` — capped at
  `MAX_EVIDENCE_ITEMS` (default 100). `evidence_truncated: true` when `failed_count` is larger.
- `record_id` comes from `record_id_column`, or — if none is set — from the first column the profile marked as `identifier`.
- `message`: extra notes, e.g. how many values could not be checked.
- **No overall score.** `summary` only counts: `checks_run` (passed + failed), `checks_failed`,
  `checks_skipped`, `quality_issue_count` (sum of `failed_count`).

Example evidence (from `quality_records.csv` with `evaluation/configs/quality_records.json`):

```json
{ "check_id": "consistency.product", "dimension": "consistency", "column": "total",
  "rule": "line total: total must equal quantity × unit_price (tolerance ±0.01)",
  "status": "failed", "evaluated_count": 51, "failed_count": 1,
  "evidence": [{ "row_number": 31, "record_id": "R030", "column": "total", "value": "204.00",
    "reason": "expected 9 × 20 = 180, found 204 (difference 24)" }] }
```

Until Phase 6 is built, `anomalies` is an empty list.

### `GET /api/reports/{report_id}` → 200 `AnalysisReport` (Phase 7)

Returns the saved report. `404 not_found` if the id does not exist.

### `GET /api/reports?limit=20&offset=0` → 200 `ReportListResponse` (Phase 7)

```json
{ "items": [{ "report_id": "…", "created_at": "…", "file_name": "quality_records.csv",
  "row_count": 50, "quality_issue_count": 5, "anomaly_flag_count": 1 }], "total": 1 }
```

## Errors

Every error uses the same shape ([`examples/error_response.json`](examples/error_response.json)):

```json
{ "error": { "code": "file_too_large", "message": "…", "details": { }, "request_id": "9b2f4c1e7a3d4e8f" } }
```

| HTTP | `code` | When |
|---|---|---|
| 400 | `invalid_config` | `config` is not valid JSON or breaks the `AnalysisConfig` rules |
| 400 | `empty_file` | The file has no data rows |
| 404 | `not_found` | Unknown path or report id |
| 405 | `method_not_allowed` | Wrong HTTP method for the path |
| 413 | `file_too_large` | File exceeds `MAX_UPLOAD_MB` |
| 415 | `unsupported_file_type` | Not `.csv` or `.xlsx` |
| 422 | `unreadable_file` | The file cannot be parsed as CSV/Excel |
| 422 | `validation_error` | Request parameters fail validation; `details` lists the fields |
| 500 | `internal_error` | Unexpected server error; details are only in the server log |

The frontend shows `message` to the user and keeps `code` for program logic.
