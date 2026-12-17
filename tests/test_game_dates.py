from pathlib import Path
import json

import pytest

from ironforge.audit import audit_file
from ironforge.report import render


def test_mdcw_review_excludes_only_confirmed_diagnostics(case_dir):
    peace = "02_conditional_peace_deals_scripted_gui.txt"
    contracts = "COLDWAR_EB_contracts_scripted_gui.txt"
    def message(filename, line, token="context_type"):
        return (f'Error: "Unexpected token: {token}, near line: {line}" in file: '
                f'"common/scripted_guis/{filename}" near line: {line}')

    excluded = [message(peace, 8), message(peace, 155), message(contracts, 6)]
    retained = [message(peace, 9), message(contracts, 8), message("other.txt", 6),
                message(peace, 8, "other_token"), excluded[0] + " (additional diagnostic)"]
    lines = [f"[20:15:32][no_game_date]: {msg}" for msg in excluded + retained]
    lines.append("[10:22:01][1970.01.01.12]: " + excluded[0])
    path = case_dir / "review.log"
    path.write_text("\n".join(lines))
    audit = audit_file(path)
    assert audit["review_counts"] == {"excluded_occurrences": 4, "explicit_errors": 5}
    assert audit["summary"]["explicit_errors"] == 9
    text = render(audit, "text")
    assert "4 known MDCW false positives excluded from review" in text
    for index, line in enumerate(lines):
        assert (line in text.splitlines()) == (3 <= index < 8)
    groups = json.loads(render(audit, "json"))["groups"]
    assert [g["message"] for g in groups if g.get("exclusion_reason")] == excluded
    evidence = sorted((o["log_line"], o["raw"]) for g in groups for o in g["occurrences"])
    assert evidence == list(enumerate(lines, 1))


FIXTURE = Path(__file__).parent / "fixtures" / "game_dates.txt"


def test_header_counts_severity_and_raw_evidence():
    audit = audit_file(FIXTURE)
    assert audit["header_counts"] == {"recognized": 7, "engine_source": 1, "game_date": 6}
    assert audit["summary"] == {
        "records": 8, "engine_records": 1, "explicit_errors": 5, "unparsed": 1, "groups": 7,
    }
    groups = audit["groups"]
    assert [g["kind"] for g in groups] == ["game_date_record"] * 5 + ["engine_record", "unparsed"]
    assert all(g["source_file"] is None and g["source_line"] is None for g in groups[:5])
    assert [g["declared_severity"] for g in groups] == ["error"] * 3 + [None, None, "error", None]
    assert (groups[5]["source_file"], groups[5]["source_line"]) == ("sample.cpp", 42)
    occurrences = sorted((o["log_line"], o["raw"]) for g in groups for o in g["occurrences"])
    assert occurrences == list(enumerate(FIXTURE.read_text().splitlines(), 1))
    first, repeat = groups[0]["occurrences"]
    assert first["game_date"] is None and first["context"] == ["no_game_date"]
    assert (repeat["timestamp"], repeat["game_date"]) == ("01:02:05", "2042.03.11.06")
    assert groups[5]["occurrences"][0]["game_date"] == "2042.03.11.07"


def test_evidence_categories_and_distinct_locations():
    audit = audit_file(FIXTURE)
    first, second, descriptor, *_ = audit["groups"]
    assert first["count"] == 2 and second["count"] == 1
    for group, line in [(first, 7), (second, 19)]:
        assert group["content_locations"] == [{"file": "common/scripted_guis/demo panel.txt", "line": line}]
    assert descriptor["content_locations"] == [{"file": "demo package.mod", "line": 2}]
    assert audit["category_counts"] == {
        "unexpected_script_token": 3, "mod_descriptor_parse": 1,
        "localisation_key_collision": 1, "capital_state_ownership_conflict": 1, "unclassified": 2,
    }
    text = render(audit, "text")
    assert "7 recognized" in text and "6 game-date" in text
    assert "unexpected_script_token = 3" in text
    assert all(o["raw"] in text for g in audit["groups"] for o in g["occurrences"])


@pytest.mark.parametrize(("message", "category"), [
    ("The game has loc key collisions.", "localisation_key_collision"),
    ("The localization key is missing", "localisation"),
    ("Attempting to set capital state #12 for Example", "unclassified"),
    ('Error: "Unexpected token: preview.jpg" in file: "mod/another.MOD" near line: 6', "mod_descriptor_parse"),
    ('Error: "Unexpected token: preview.jpg" in file: "events/another.txt" near line: 6', "unexpected_script_token"),
    ("Loaded file: sample.mod line: 4", "unclassified"),
])
def test_category_requires_message_evidence(case_dir, message, category):
    path = case_dir / "message.txt"
    path.write_text("[02:04:06][no_game_date]: " + message)
    group, = audit_file(path)["groups"]
    assert group["inferred_category"] == category
    assert group["declared_severity"] == ("error" if message.startswith("Error:") else None)


@pytest.mark.parametrize("header", ["[24:10:11][no_game_date]", "[20:10:11][2042.13.01.12]",
                                     "[20:10:11][2042.01.01.24]", "[20:10:11][arbitrary]"])
def test_unsupported_headers_stay_unparsed(case_dir, header):
    path = case_dir / "bad.txt"
    path.write_text(header + ": Error: Malformed")
    audit = audit_file(path)
    assert audit["header_counts"]["recognized"] == 0
    assert audit["summary"]["unparsed"] == 1 and audit["summary"]["explicit_errors"] == 0
