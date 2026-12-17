"""Group exact diagnostics and keep parser evidence distinct from interpretation."""

from collections import Counter
from pathlib import Path
import re

from .parser import Record, parse_records, read_log


UNEXPECTED_TOKEN = re.compile(r'\bunexpected\s+token\s*:\s*[^\s"]', re.I)
CATEGORY_RULES = (
    ("localisation_key_collision", re.compile(r"\b(?:loc|locali[sz]ation)\s+key\s+collisions?\b", re.I)),
    ("capital_state_ownership_conflict", re.compile(
        r"\bset\s+capital\s+state\b[^\n]*?\b(?:do\s+not|don['’]?t)\s+own\s+it\b", re.I)),
    ("localisation", re.compile(r"\blocali[sz]ation\b|\bmissing loc key\b", re.I)),
    ("missing_asset", re.compile(
        r"\b(?:could not find|couldn't find|failed to (?:find|load)|missing|cannot open)"
        r"\s+(?:the\s+)?(?:file|texture|sprite|sound|asset)\b", re.I)),
    ("script", re.compile(
        r"\b(?:unknown|invalid|unexpected)\s+(?:effect|trigger|token)\b"
        r"|\bscript(?:ing)? error\b", re.I)),
)
CONTENT_LOCATION = re.compile(
    r"""
    \bfile\s*:\s*
    (?:
        "([^"\n]+)" | '([^'\n]+)'       # Quoted filenames may contain commas.
        | ((?:(?!\bfile\s*:)[^\n,])+?)  # Stop before the next file field.
    )
    (?:[ \t]*,[ \t]*|[ \t]+)
    (?:near[ \t]+)?line\s*:\s*(\d{1,10})\b
    """,
    re.IGNORECASE | re.VERBOSE,
)
SEVERITY_TAGS = {"E": "error", "ERROR": "error", "W": "warning", "WARNING": "warning",
                 "I": "info", "INFO": "info"}
MESSAGE_LEVEL = re.compile(r"^(error|warning|info)\s*:", re.I)

# Match the complete diagnostic, including both reported line numbers. Similar
# messages at other locations still need individual review.
MDCW_FALSE_POSITIVES = {
    f'Error: "Unexpected token: context_type, near line: {line}" in file: '
    f'"common/scripted_guis/{filename}" near line: {line}'
    for filename, line in (
        ("02_conditional_peace_deals_scripted_gui.txt", 8),
        ("02_conditional_peace_deals_scripted_gui.txt", 155),
        ("COLDWAR_EB_contracts_scripted_gui.txt", 6),
    )
}


def review_groups(audit: dict) -> list[dict]:
    return [group for group in audit["groups"] if not group.get("exclusion_reason")]


def declared_level(record: Record) -> str | None:
    for tag in record.context:
        if tag.upper() in SEVERITY_TAGS:
            return SEVERITY_TAGS[tag.upper()]
    match = MESSAGE_LEVEL.match(record.message)
    return match[1].lower() if match else None


def classify(record: Record) -> str:
    if record.timestamp is not None:
        if UNEXPECTED_TOKEN.search(record.message):
            if any(ref["file"].lower().endswith(".mod") for ref in content_locations(record.message)):
                return "mod_descriptor_parse"
            return "unexpected_script_token"
        for category, pattern in CATEGORY_RULES:
            if pattern.search(record.message):
                return category
    return "unclassified"


def content_locations(message: str) -> list[dict]:
    locations = []
    for match in CONTENT_LOCATION.finditer(message):
        path = next(part for part in match.groups()[:3] if part is not None)
        locations.append({"file": path, "line": int(match[4])})
    return locations


def audit_file(path: Path, encoding: str | None = None) -> dict:
    text, codec = read_log(path, encoding)
    groups = {}
    records = parse_records(text)
    confirmed_errors = 0
    kinds = Counter()
    categories = Counter()
    for record in records:
        kind = record.kind
        recognized = kind != "unparsed"
        kinds[kind] += 1
        severity = declared_level(record) if recognized else None
        if severity == "error":
            confirmed_errors += 1
        key = (kind, severity, record.source_file, record.source_line, record.message)
        if key not in groups:
            groups[key] = {
                "kind": kind, "declared_severity": severity,
                "inferred_category": classify(record), "message": record.message,
                "source_file": record.source_file, "source_line": record.source_line,
                "content_locations": content_locations(record.message) if recognized else [],
                "count": 0, "occurrences": [],
            }
            if kind == "game_date_record" and record.message.rstrip("\n") in MDCW_FALSE_POSITIVES:
                groups[key]["exclusion_reason"] = "Project lead identified this MDCW diagnostic as a false positive."
        group = groups[key]
        categories[group["inferred_category"]] += 1
        group["count"] += 1
        group["occurrences"].append({
            "log_line": record.log_line, "timestamp": record.timestamp,
            "game_date": record.game_date, "context": list(record.context), "raw": record.raw,
        })
    excluded = sum(g["count"] for g in groups.values() if "exclusion_reason" in g)
    return {
        "schema_version": 1, "input": str(path), "encoding": codec,
        "header_counts": {"recognized": len(records) - kinds["unparsed"],
                          "engine_source": kinds["engine_record"], "game_date": kinds["game_date_record"]},
        "category_counts": dict(categories),
        "review_counts": {"excluded_occurrences": excluded, "explicit_errors": confirmed_errors - excluded},
        "summary": {"records": len(records), "engine_records": kinds["engine_record"],
                    "explicit_errors": confirmed_errors,
                    "unparsed": kinds["unparsed"], "groups": len(groups)},
        "groups": list(groups.values()),
    }
