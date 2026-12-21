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
| GET | `/api/me` | Signed-in user, auth mode, workspaces (creates "My workspace" on first call) | A1 | ✅ built |
| GET, POST | `/api/workspaces` | List or create workspaces | A1 | ✅ built |
| POST | `/api/datasets` | Upload into a workspace (multipart `file`, optional `workspace_id`, `sheet_name`); starts a session at version 1 | A1 | ✅ built |
| GET | `/api/datasets?workspace_id=&limit=&offset=` | Datasets, newest first, with versions and report summaries | A1 | ✅ built |
| GET | `/api/datasets/{id}` | One dataset (`DatasetOut`) | A1 | ✅ built |
| POST | `/api/datasets/{id}/analyze` | Analyse the current version (JSON body: `AnalysisConfig`, optional); saves and returns the `AnalysisReport` | A1 | ✅ built |
| GET | `/api/analyses/{id}` | Reopen a saved report, also after the files expired | A1 | ✅ built |
| DELETE | `/api/datasets/{id}` | Delete the working copies now; reports stay | A1 | ✅ built |
| POST | `/api/datasets/{id}/recommendations/ai` | AI suggestions, checked by the guardrail validator | A5 | ✅ built |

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

#### Possible anomalies (Phase 6)

`anomalies` holds one `AnomalyResult` per method. They are **possible anomalies for review**,
not errors: they are never counted in `quality_issue_count`, and every result carries the `note`
*"Possible anomalies for review. An unusual value is not necessarily an error."*

| `method` | Runs | Flags a value when | Extra fields on each flag |
|---|---|---|---|
| `iqr` (baseline) | always | it is below Q1 − k × IQR or above Q3 + k × IQR of its column (k = `anomaly.iqr_multiplier`, default 1.5; quartiles by linear interpolation) | `lower_bound`, `upper_bound` |
| `isolation_forest` | `anomaly.use_isolation_forest: true` | it is among the `isolation_forest_contamination` share (default 5%) of values that scikit-learn's `IsolationForest` (100 trees, `random_state` default 42) isolates fastest | `score` (higher = more unusual, about 0.3–0.9) |

- Columns: `anomaly.columns`, or every column profiled as `numeric` (identifiers are never scanned).
  Each column is scanned on its own, so both methods can be compared value by value.
- `columns_checked`: columns actually scanned. `parameters.skipped_columns` explains the rest:
  not in the file, not numeric, too few values (IQR < 5, forest < 10), or no spread (IQR = 0).
- `parameters.fences` (IQR): `q1`, `q3`, `iqr`, `lower`, `upper` per column.
- `flag_count`: all flags; `flags` is capped at `MAX_EVIDENCE_ITEMS` (`flags_truncated`).
- `summary.anomaly_flag_count`: sum of `flag_count` over methods (a value flagged by both counts twice).

Example flag (IQR on `numeric_anomalies.csv`):

```json
{ "row_number": 13, "record_id": "M013", "column": "measurement", "value": 412.0,
  "reason": "412 is above the upper fence 119.33 (Q3 104.72 + 1.5 × IQR 9.74)",
  "lower_bound": 80.37, "upper_bound": 119.33, "score": null }
```

### Accounts, workspaces and dataset sessions (A1)

- **Sign-in:** every A1 endpoint needs `Authorization: Bearer <Supabase access token>` when the
  backend runs with `AUTH_MODE=supabase`. The token must be signed by the project, have the
  `authenticated` audience, not be expired, and carry the user id in `sub`. With `AUTH_MODE=dev`
  (local only, refused in production) no token is needed and everything belongs to one dev user.
- **Ownership:** every lookup joins to the workspace and requires `owner_id` = the signed-in user.
  Someone else's id returns the same `404 not_found` as an id that does not exist.
- **Sessions:** a dataset keeps private working copies (one Parquet file per version) for
  `DATASET_TTL_HOURS` (default 24). Then, or after `DELETE`, the files are removed and `status`
  becomes `expired` or `deleted`; analysing returns `410 dataset_expired`. Saved reports stay.
- **Versions:** version 1 is the upload (`created_by: "upload"`, `parent_number: null`). Later
  versions (A2) record the step that made them and their parent: the lineage (see below).
- **Saved analyses:** `POST /api/datasets/{id}/analyze` returns the same `AnalysisReport` as the
  one-off endpoint and stores it; its `report_id` opens it again at `GET /api/analyses/{id}`.
- The one-off `POST /api/analyses` (no account, nothing saved) still works for quick checks.

### Cleaning steps (A2)

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/operations` | The 10 operations, each with its JSON parameter schema |
| POST | `/api/datasets/{id}/preview` | Preview steps on the current version; nothing is saved |
| POST | `/api/datasets/{id}/apply` | Apply previewed, approved steps; one new version per step (201) |
| GET | `/api/datasets/{id}/history` | Versions and applied steps (kept after the files expire) |
| GET | `/api/datasets/{id}/rows?version=&offset=&limit=` | A page of rows (max 100) of any version |

A step is `{"operation": "<name>", ...parameters}`; unknown operations or fields are refused
(`422 validation_error`). Every cell stays text or empty; no operation invents values.

| `operation` | Parameters | Removes data? |
|---|---|---|
| `remove_duplicates` | `columns` (optional; default every column), `keep`: `first`/`last` | yes |
| `remove_empty_rows` | — | yes |
| `trim_whitespace` | `columns`, `collapse_inner` (default true) | no |
| `change_case` | `columns`, `case`: `lower`/`upper`/`title` | no |
| `replace_values` | `column`, `from_value`, `to_value`, `match_case` (default true) | only if `to_value` is empty |
| `handle_missing` | `column`, `strategy`: `flag`/`fill`/`drop_rows`, `fill_value`, `flag_column` | only `drop_rows` |
| `convert_type` | `column`, `target`: `number`/`date`/`boolean`/`text` | no; values that fail are reported and kept |
| `standardize_dates` | `column`, `input_format` (`auto` or a format), `output_format` | no; a date whose time would be cut off is reported and kept |
| `map_categories` | `column`, `mapping` {old: new}, `ignore_case` | only if a new value is empty |
| `rename_drop_columns` | `rename` {old: new}, `drop` [columns] | only `drop` |

Date formats: `YYYY-MM-DD`, `YYYY-MM-DD hh:mm:ss`, `YYYY-MM-DDThh:mm:ss`, `YYYY-MM-DD hh:mm`,
`DD.MM.YYYY`, `DD.MM.YYYY hh:mm`, `DD/MM/YYYY`, `MM/DD/YYYY`, `YYYY/MM/DD`. `auto` tries the
column's most common format first, then the others, day-first before month-first.

**Preview** — request `{"version": 1, "steps": [ … ]}` (1–20 steps, run in order). Response:

```json
{ "dataset_id": "…", "version": 1, "result_version": 2, "preview_id": "3f9c…",
  "removes_data": true, "changes_anything": true,
  "steps": [{ "index": 0, "operation": "remove_duplicates", "label": "Remove duplicate rows",
    "summary": "Removes 1 repeated row (comparing record_id; keeps the first one).",
    "removes_data": true, "rows_before": 51, "rows_after": 50, "rows_removed": 1,
    "columns_before": ["record_id", "…"], "columns_after": ["record_id", "…"],
    "columns_added": [], "columns_removed": [], "columns_renamed": {}, "cells_changed": 0,
    "changes": [], "removed_rows": [{ "row_number": 12, "values": { "record_id": "R011", "…": "…" } }],
    "problem_count": 0, "problems": [] }] }
```

`changes` (row, column, before, after), `removed_rows` and `problems` hold up to 20 examples
each; the counts are complete. Row numbers are 1-based, header not counted, in the version the
step starts from.

**Apply** — the preview request plus `preview_id` and `confirm_data_removal`. The rules:

1. `version` must still be the current version, otherwise `409 version_conflict`
   (`details: {your_version, current_version}`): an outdated preview is never applied.
2. `preview_id` must match these exact steps on this version, otherwise `409 preview_mismatch`.
3. A step that removes rows, columns or values needs `confirm_data_removal: true`,
   otherwise `400 confirmation_required`.
4. Steps that change nothing are refused with `422 nothing_to_apply`.
5. Each step writes a new version (`parent_number` = the previous one, `created_by` = the
   operation) and a history entry with its parameters, counts, `approved_by` and `approved_at`.
   Version 1 is never changed. All steps are saved together or not at all.

Response `201`: `{"dataset": <DatasetOut>, "steps": [<applied step>]}`. Run
`POST /api/datasets/{id}/analyze` afterwards to check the new version.


### Recommendations (A3)

Rule-based suggestions: each one points to a real finding, proposes steps from the
operation registry, and explains why and what could go wrong. **Nothing changes until
the user previews and approves the steps** with the normal A2 flow.

| Method and path | What it does |
|---|---|
| `POST /api/datasets/{id}/recommendations` | Generate (or return the saved) recommendations for the newest report of the **current** version. Optional body `{ "analysis_id": … }`. 409 `analysis_required` when that version has no report yet. Idempotent. |
| `GET /api/datasets/{id}/recommendations?version=` | The saved recommendations of a version (default: current), most important first. Each has `stale: true` once the dataset moved on. |
| `POST /api/datasets/{id}/recommendations/{rid}/reject` | Dismiss one. Changes no data. 409 `recommendation_closed` if already decided. |

A `Recommendation` has `kind` `fix` (with `steps`, dry-run on the real data, so they are valid
and change something) or `review` (a person must decide; `steps` is empty), plus `title`,
`explanation`, `risks[]`, `finding` (`kind`, `id`, `columns`, `count`, `rows[]`, `examples[]`),
`alternatives[]` (other step lists), `removes_data`, `cells_changed`, `rows_removed`, `decision`
(`pending | accepted | rejected`), `source` (`rule` or `ai`) and, for `ai`, `ai` = `{provider, model, prompt, prompt_version, run_id}`.

To apply one, send the steps through `POST /datasets/{id}/apply` as usual and add
`recommendation_id` (and `alternative_index` for an alternative). The server then checks the
recommendation is pending, was made for this version, and that the steps are **exactly** its
steps; the new step is stored with `source: "rule"` and `recommendation_id`, and the
recommendation becomes `accepted`.

Rules (`rule_id`): `empty_rows`, `stray_whitespace`, `spelling_variants`, `mixed_date_formats`,
`wrong_type`, `invalid_date`, `duplicate_rows`, `duplicate_key`, `missing_required`,
`out_of_range`, `inconsistent_total` (review), `anomaly_review` (review). Safety rules: no value
is invented (bad values are emptied or marked, never guessed); steps are never built from
truncated evidence; anomalies and inconsistent totals are review-only.

### AI (A4)

Every AI task goes through one gateway: providers are tried in the order of `LLM_CHAIN`; a failing
one is retried once, then skipped for a short rest while the next one answers. Answers must be JSON
that matches the prompt's output model. Only summaries and masked examples are ever sent.

| Method and path | What it does |
|---|---|
| `GET /api/ai/status` | `enabled`, `providers[]` (`name`, `model`, `state` = `ready` / `resting` / `missing_key`, `resting_seconds`), `prompts[]` (`name`, `version`) and your own 24 h `usage` (`calls_24h`, `errors_24h`, `fallbacks_24h`, `by_provider`). Never shows keys. |
| `POST /api/ai/ping` | Sends a tiny test prompt. Returns `ok`, `provider`, `model`, `fallback_used`, `attempts`, `latency_ms`, `failures[]`. 503 `ai_unavailable` when no provider answered. It has no usage limit yet (A9 adds one). |

`ai_unavailable` (503) has `details.reason` = `not_configured` (empty chain) or `all_failed`, and
`details.attempts[]` with the `provider` and `kind` of each failure (`rate_limit`, `timeout`,
`unavailable`, `auth`, `bad_request`, `bad_output`, `resting`).

### AI recommendations (A5)

| Method and path | What it does |
|---|---|
| `POST /api/datasets/{id}/recommendations/ai` | Ask the AI for suggestions on the newest report of the current version. Returns the same `RecommendationList` as A3 (rule-based and AI items together) with `ai_run`. Calling again returns the saved result without a new AI call, unless the last run was `unavailable`. 409 `analysis_required` without a report. |

`ai_run`: `status` (`ok` / `partial` / `all_blocked` / `no_suggestions` / `unavailable`), `provider`,
`model`, `prompt`, `prompt_version`, `latency_ms`, `findings_sent`, `suggested`, `accepted`,
`blocked[]` (`finding_id`, `title`, `reasons[]` with `code` and `message`) and `message`. `GET
/recommendations` also returns the newest `ai_run` of the report.

Guardrail codes: `unknown_finding`, `duplicate_finding`, `review_only_finding`, `no_steps`,
`too_many_steps`, `operation_not_allowed` (anything outside the 9 allowed operations, including
renaming or dropping columns), `invalid_parameters`, `unknown_column`, `off_target`,
`wrong_column_type`, `invented_value`, `not_executable`, `no_effect`, `removes_too_much`,
`no_explanation`. AI text is shown as plain text: tags and control characters removed, emails,
URLs and long numbers masked. When no provider answers, the call still returns 200 with
`status: "unavailable"` and only the rule-based items.

### Plain-language plans (A6)

`POST /api/datasets/{id}/plan` with `{"request": "…"}` (1–1000 characters) returns `status`
(`ok` / `blocked` / `no_plan` / `unavailable`), `version`, `steps`, `explanation`, `message`,
`blocked[]`, `removes_data`, `recommendation_id`, `provider` and `model`. It changes nothing: send
`steps` to `/preview`, then `/apply` with `recommendation_id`. A plan with one bad step is blocked
as a whole. 409 `analysis_required` when the current version has no report.

### Suggested rules and questions (A7)

| Method and path | What it does |
|---|---|
| `POST /api/datasets/{id}/rules/suggest` | AI-suggested quality rules for the current version. Returns `status` (`ok` / `no_rules` / `unavailable`), `config` (an `AnalysisConfig` holding only the rules that fit the table), `reasons[]` (`rule`, `why`), `dropped[]` (`rule`, `reason`), `provider`, `model`. Runs no check: send `config` to `/analyze`. |
| `POST /api/datasets/{id}/ask` | `{"question": "…"}` (1–500 characters). The AI answers from a masked summary of the table and its checks, never the rows. Returns `status` (`ok` / `unavailable`), `answer` (plain text), `provider`, `model`. |

Both need a report of the current version (409 `analysis_required`).

### Daily AI limit (A9)

Every AI request (suggestions, plans, suggested rules, questions) counts towards `AI_DAILY_LIMIT`
per user per 24 hours (default 50; 0 = no limit). Past it: 429 `ai_limit_reached`. A saved result
returned again costs nothing.

### Export and recipes (A8)

| Method and path | What it does |
|---|---|
| `GET /api/datasets/{id}/export?format=csv\|xlsx&version=N` | Download a version (default: current). Text that a spreadsheet would run as a formula gets a leading `'`. |
| `GET /api/recipes` | Your saved recipes, newest first. |
| `POST /api/recipes` | `{"dataset_id", "name"}`: save that dataset's applied steps (at most 20). |
| `DELETE /api/recipes/{id}` | Delete a recipe. |

A recipe is replayed by sending its `steps` to `/preview` and `/apply`, like any other change.

## Errors

Every error uses the same shape ([`examples/error_response.json`](examples/error_response.json)):

```json
{ "error": { "code": "file_too_large", "message": "…", "details": { }, "request_id": "9b2f4c1e7a3d4e8f" } }
```

| HTTP | `code` | When |
|---|---|---|
| 400 | `invalid_config` | `config` is not valid JSON or breaks the `AnalysisConfig` rules |
| 400 | `empty_file` | The file has no data rows |
| 401 | `not_authenticated` | Missing, invalid or expired sign-in token |
| 404 | `not_found` | Unknown path or id, or it belongs to another user |
| 410 | `dataset_expired` | The dataset's working copy expired or was deleted |
| 503 | `auth_unavailable` | The Supabase signing keys could not be fetched |
| 409 | `version_conflict` | The steps were planned for a version that is no longer current |
| 409 | `preview_mismatch` | The steps sent to apply are not the ones previewed |
| 400 | `confirmation_required` | A step removes data and `confirm_data_removal` is not true |
| 422 | `invalid_step` | A step cannot run on this data, e.g. an unknown column (`details` says which) |
| 422 | `nothing_to_apply` | The steps would not change anything |
| 409 | `analysis_required` | Recommendations need a report of the current version: run the checks first |
| 409 | `recommendation_mismatch` | The steps are not those of the recommendation, or it was made for another version |
| 409 | `recommendation_closed` | The recommendation was already accepted or dismissed |
| 503 | `ai_unavailable` | No AI provider answered (or none is configured); everything else still works |
| 405 | `method_not_allowed` | Wrong HTTP method for the path |
| 413 | `file_too_large` | File exceeds `MAX_UPLOAD_MB` |
| 415 | `unsupported_file_type` | Not `.csv` or `.xlsx` |
| 422 | `unreadable_file` | The file cannot be parsed as CSV/Excel |
| 422 | `validation_error` | Request parameters fail validation; `details` lists the fields |
| 500 | `internal_error` | Unexpected server error; details are only in the server log |

The frontend shows `message` to the user and keeps `code` for program logic.
