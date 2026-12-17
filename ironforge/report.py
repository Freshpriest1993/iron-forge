"""Render the same audit data in machine-readable and human-readable form."""

import json

from .audit import review_groups


def render(audit: dict, output_format: str) -> str:
    if output_format == "json":
        return json.dumps(audit, ensure_ascii=False, indent=2) + "\n"
    if output_format != "text":
        raise ValueError(f"Unknown report format {output_format!r}")
    summary = audit["summary"]
    lines = [
        f"Operation Iron Forge | {audit['input']} ({audit['encoding']})",
        f"{summary['records']} records | {summary['engine_records']} engine records | "
        f"{summary['explicit_errors']} explicitly marked errors | "
        f"{summary['unparsed']} unparsed | {summary['groups']} groups",
    ]
    if "header_counts" in audit:
        headers = audit["header_counts"]
        lines.append(f"{headers['recognized']} recognized | {headers['engine_source']} engine-source | "
                     f"{headers['game_date']} game-date")
    if audit.get("category_counts"):
        lines.append("Inferred categories by occurrence")
        lines.extend(f"  {category} = {count}" for category, count in audit["category_counts"].items())
    review = audit.get("review_counts", {})
    if review.get("excluded_occurrences"):
        lines.append(f"{review['excluded_occurrences']} known MDCW false positives excluded from review | "
                     f"{review['explicit_errors']} explicit errors for review (JSON retains all evidence)")
    for group in review_groups(audit):
        lines.extend(["", f"{group['count']} occurrence(s) | {group['kind']} | "
                      f"declared severity = {group['declared_severity'] or 'unspecified'} | "
                      f"inferred category = {group['inferred_category']}"])
        if group["source_file"]:
            lines.append(f"Engine source = {group['source_file']}:{group['source_line']}")
        for location in group["content_locations"]:
            lines.append(f"Content reference = {location['file']}:{location['line']}")
        for occurrence in group["occurrences"]:
            lines.extend([f"Log line {occurrence['log_line']}", occurrence["raw"]])
    return "\n".join(lines) + "\n"
