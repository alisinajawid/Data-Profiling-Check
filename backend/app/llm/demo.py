"""Offline answers for LLM_CHAIN=fake (local development and demos without keys).

It reads the same fenced prompt a real model gets and answers with simple, fixed
suggestions per finding type, so the whole AI flow (prompt -> guardrails -> preview ->
apply) can be shown and tested without network. It is not a model: the evaluation always
names the provider, and "fake" can never run in production (see config).
"""

from __future__ import annotations

import json
import re
from collections import defaultdict

from app.llm.providers import CompletionRequest

FENCE = re.compile(r'<data name="(\w+)">\n(.*?)\n</data>', re.DOTALL)


def _fenced(request: CompletionRequest) -> dict[str, object]:
    found: dict[str, object] = {}
    for message in request.messages:
        for name, text in FENCE.findall(message.content):
            try:
                found[name] = json.loads(text.replace("<\\/data", "</data"))
            except ValueError:
                found[name] = text
    return found


def _variants(table: dict, column: str) -> dict[str, str]:
    """Map rarer spellings of a label to its most common spelling (same letters, other case)."""
    for entry in table.get("columns", []):
        if entry.get("name") != column or not isinstance(entry.get("values"), dict):
            continue
        groups: dict[str, list[tuple[str, int]]] = defaultdict(list)
        for value, count in entry["values"].items():
            groups[value.strip().casefold()].append((value, count))
        mapping = {}
        for spellings in groups.values():
            if len(spellings) > 1:
                best = max(spellings, key=lambda s: s[1])[0]
                mapping.update({value: best for value, _ in spellings if value != best})
        return mapping
    return {}


def _suggest(finding: dict, table: dict) -> dict:
    kind, columns, count = finding["type"], finding["columns"], finding["count"]
    first = columns[0] if columns else ""
    review = {
        "finding_id": finding["id"],
        "kind": "review",
        "title": f"Check {count} value(s) in {first} by hand",
        "explanation": "These values look wrong, but only a person who knows the data can say what "
        "the right value is. Look at the listed rows and correct them at the source.",
        "risks": [],
        "steps": [],
    }
    if finding.get("review_only"):
        return review
    fix = {"finding_id": finding["id"], "kind": "fix", "risks": []}
    if kind == "empty_rows":
        return fix | {
            "title": f"Remove {count} empty row(s)",
            "explanation": "Some rows have no values at all. Removing them makes counts and averages correct.",
            "risks": ["Row numbers after the removed rows move up."],
            "steps": [{"operation": "remove_empty_rows"}],
        }
    if kind == "stray_whitespace":
        return fix | {
            "title": "Remove extra spaces",
            "explanation": "Some values have spaces at the start or end, so the same word is counted as two "
            "different values. Trimming the spaces makes them match.",
            "steps": [{"operation": "trim_whitespace", "columns": columns, "collapse_inner": True}],
        }
    if kind == "duplicate_rows":
        return fix | {
            "title": f"Remove {count} repeated row(s)",
            "explanation": "Some rows are exact copies of an earlier row. Keeping only the first copy stops "
            "them from being counted twice.",
            "risks": ["The removed copies cannot be told apart from the kept row."],
            "steps": [{"operation": "remove_duplicates", "keep": "first"}],
        }
    if kind == "spelling_variants":
        mapping = _variants(table, first)
        if mapping:
            return fix | {
                "title": f"Use one spelling in {first}",
                "explanation": "The same label is written in different ways (for example with other capital "
                "letters). Using the most common spelling everywhere makes them group together.",
                "steps": [{"operation": "map_categories", "column": first, "mapping": mapping}],
            }
    if kind == "mixed_date_formats":
        return fix | {
            "title": f"Write all dates in {first} the same way",
            "explanation": "Dates in this column use different formats, so they sort and compare wrongly. "
            "Writing them all as year-month-day fixes that.",
            "risks": ["Dates like 03/04 could be day-first or month-first; check a few in the preview."],
            "steps": [{"operation": "standardize_dates", "column": first, "input_format": "auto"}],
        }
    if kind == "missing_required":
        return fix | {
            "title": f"Mark the {count} empty cell(s) in {first}",
            "explanation": "A required column has empty cells. Adding a yes/no column that marks them lets "
            "you find and fill them later without guessing values.",
            "steps": [{"operation": "handle_missing", "column": first, "strategy": "flag"}],
        }
    return review


def _plan(wanted: str, table: dict) -> dict:
    """Keyword matching, enough for demos of the plain-language flow."""
    text = wanted.lower()
    columns = table.get("columns", [])
    texts = [c["name"] for c in columns if c.get("type") in ("text", "categorical")]
    steps: list[dict] = []
    if re.search(r"empty rows|blank rows", text):
        steps.append({"operation": "remove_empty_rows"})
    if texts and re.search(r"spaces|whitespace|trim", text):
        steps.append({"operation": "trim_whitespace", "columns": texts})
    if re.search(r"duplicate|repeated", text):
        steps.append({"operation": "remove_duplicates", "keep": "first"})
    if re.search(r"\bdates?\b", text):
        steps += [
            {"operation": "standardize_dates", "column": c["name"], "input_format": "auto"}
            for c in columns
            if c.get("type") == "date"
        ]
    if not steps:
        return {"steps": [], "cannot_do": "The offline demo does not understand this request."}
    return {"steps": steps, "explanation": "Steps matching the words of the request (offline demo)."}


def respond(request: CompletionRequest) -> str:
    data = _fenced(request)
    if "request" in data:
        table = data.get("table") if isinstance(data.get("table"), dict) else {}
        return json.dumps(_plan(str(data["request"]), table))
    if "question" in data:
        return json.dumps({"answer": "This is the offline demo, not a language model, so it cannot answer "
                           "questions. The Quality and Anomalies tabs list every problem the checks found."})
    if "date_formats" in data:
        table = data.get("table") if isinstance(data.get("table"), dict) else {}
        return json.dumps(_rules(table))
    findings = data.get("findings")
    if not isinstance(findings, list):
        return '{"ok": true}'  # the ping prompt
    table = data.get("table") if isinstance(data.get("table"), dict) else {}
    return json.dumps({"recommendations": [_suggest(f, table) for f in findings]})  # type: ignore[arg-type]


def _rules(table: dict) -> dict:
    """Offline stand-in for suggested rules: id-like columns are required and unique, date
    columns are YYYY-MM-DD. A keyword heuristic, not a model."""
    out: dict = {"required_columns": [], "key_columns": [], "range_rules": [], "date_rules": [], "why": {}}
    rows = table.get("rows")
    for column in table.get("columns", []):
        if not isinstance(column, dict):
            continue
        name, kind = str(column.get("name", "")), column.get("type")
        if kind == "identifier" or name.lower().endswith("id"):
            out["required_columns"].append(name)
            if column.get("distinct") == rows:
                out["key_columns"].append(name)
        if kind == "date":
            out["date_rules"].append({"column": name, "format": "YYYY-MM-DD", "why": "Offline demo default."})
    out["why"] = {"required_columns": "Identifier columns (offline demo).", "key_columns": "Unique identifiers."}
    return out
