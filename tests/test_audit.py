import codecs
import json
from pathlib import Path

import pytest

from ironforge.audit import audit_file
from ironforge.parser import parse_records
from ironforge.report import render


FIXTURES = Path(__file__).parent / "fixtures"


def test_grouping_and_source_evidence():
    audit = audit_file(FIXTURES / "normal.txt")
    assert audit["summary"] == {
        "records": 4, "engine_records": 4, "explicit_errors": 2, "unparsed": 0, "groups": 3
    }
    effect, localisation, asset = audit["groups"]
    assert [group["inferred_category"] for group in audit["groups"]] == [
        "script", "localisation", "missing_asset"
    ]
    assert (effect["source_file"], effect["source_line"]) == ("effect.cpp", 214)
    assert effect["content_locations"] == [{"file": "common/ideas/forge_demo.txt", "line": 18}]
    assert effect["count"] == 2
    assert [o["log_line"] for o in effect["occurrences"]] == [1, 3]
    assert [o["timestamp"] for o in effect["occurrences"]] == ["09:10:11", "09:11:15"]
    assert effect["occurrences"][1]["context"] == ["1937.03.01.09"]
    assert localisation["declared_severity"] == "warning"
    assert asset["declared_severity"] is None
    assert json.loads(render(audit, "json")) == audit
    report = render(audit, "text")
    for line in (FIXTURES / "normal.txt").read_text().splitlines():
        assert line in report


def test_unparsed_and_multiline_evidence():
    audit = audit_file(FIXTURES / "mixed.txt")
    orphan, script, bad_clock, generic, bad_header = audit["groups"]
    assert audit["summary"]["unparsed"] == 3
    assert audit["summary"]["explicit_errors"] == 1
    assert [g["occurrences"][0]["log_line"] for g in audit["groups"]] == [1, 2, 6, 7, 8]
    assert orphan["kind"] == bad_clock["kind"] == bad_header["kind"] == "unparsed"
    assert bad_clock["occurrences"][0]["timestamp"] is None
    assert bad_clock["source_line"] is None
    assert bad_header["message"] == "[broken header\n    preserved continuation"
    assert script["message"] == (
        'Unexpected token\n    while reading file: "events/forge demo.txt" line: 7\n'
        '\n    expected closing brace'
    )
    assert script["declared_severity"] == "error"
    assert script["content_locations"] == [{"file": "events/forge demo.txt", "line": 7}]
    assert generic["kind"] == "engine_record"
    assert generic["inferred_category"] == "unclassified"


@pytest.mark.parametrize("data", [b"", b"\r\n \t\r\n"])
def test_empty_log(case_dir, data):
    path = case_dir / "empty.txt"
    path.write_bytes(data)
    audit = audit_file(path)
    assert not any(audit["summary"].values())
    assert audit["groups"] == []
    assert "0 records" in render(audit, "text")


@pytest.mark.parametrize(("codec", "prefix", "detected"), [
    ("utf-8", b"", "utf-8"), ("utf-8", codecs.BOM_UTF8, "utf-8-sig"),
    ("utf-16-le", codecs.BOM_UTF16_LE, "utf-16"),
    ("utf-16-be", codecs.BOM_UTF16_BE, "utf-16"),
    ("utf-32-le", codecs.BOM_UTF32_LE, "utf-32"),
    ("utf-32-be", codecs.BOM_UTF32_BE, "utf-32"),
    ("cp1252", b"", "cp1252"),
])
def test_encodings(case_dir, codec, prefix, detected):
    path = case_dir / "encoding.txt"
    entry = "[10:20:30][file.cpp:7]: Café – résumé"
    path.write_bytes(prefix + (entry + "\r\n").encode(codec))
    audit = audit_file(path)
    assert audit["encoding"] == detected
    assert audit["groups"][0]["occurrences"][0]["raw"] == entry


def test_explicit_encoding(case_dir):
    path = case_dir / "bomless.txt"
    path.write_bytes("[10:20:30][file.cpp:7]: 日本語".encode("utf-16-le"))
    with pytest.raises(ValueError, match="--encoding"):
        audit_file(path)
    assert audit_file(path, "utf-16-le")["groups"][0]["message"] == "日本語"


def test_group_identity(case_dir):
    path = case_dir / "distinct.txt"
    lines = [
        "[00:00:00][E][a.cpp:1]: Same",
        "[00:00:01][W][a.cpp:1]: Same",
        "[00:00:02][E][b.cpp:1]: Same",
        "[00:00:03][E][a.cpp:2]: Same",
        "[00:00:04][E][a.cpp:1]: Same ",
        "[00:00:01][E][a.cpp:1]: Same",
    ]
    path.write_bytes("\r".join(lines).encode())
    audit = audit_file(path)
    assert [group["count"] for group in audit["groups"]] == [2, 1, 1, 1, 1]


def test_fractional_time_extra_context_and_spacing():
    records = parse_records("[12:34:56.789][E][no_game_date][engine.cpp:15]:  detail\n\ttrace")
    assert records[0].timestamp == "12:34:56.789"
    assert records[0].message == " detail\n\ttrace"
    assert records[0].context == ("E", "no_game_date")


def test_prose_cannot_confirm_engine_error(case_dir):
    path = case_dir / "fragment.txt"
    path.write_text("Error: Unknown trigger forge_missing")
    (group,) = audit_file(path)["groups"]
    assert (group["kind"], group["declared_severity"], group["inferred_category"]) == (
        "unparsed", None, "unclassified"
    )


@pytest.mark.parametrize(("wire_codec", "marker", "choice"), [
    ("utf-8", codecs.BOM_UTF8, "UTF8"),
    ("utf-16-le", codecs.BOM_UTF16_LE, "UTF_16_LE"),
    ("utf-16-be", codecs.BOM_UTF16_BE, "utf-16-be"),
    ("utf-32-le", codecs.BOM_UTF32_LE, "utf-32-le"),
    ("utf-32-be", codecs.BOM_UTF32_BE, "utf-32-be"),
    ("utf-8", codecs.BOM_UTF8, "utf-8-sig"),
    ("utf-16-be", codecs.BOM_UTF16_BE, "utf-16"),
    ("utf-32-le", codecs.BOM_UTF32_LE, "utf-32"),
])
def test_explicit_matching_bom(case_dir, wire_codec, marker, choice):
    path = case_dir / "marked.txt"
    raw = "[12:00:00][E][engine.cpp:1]: Keep interior \ufeff character"
    path.write_bytes(marker + raw.encode(wire_codec))
    explicit = audit_file(path, choice)
    assert explicit["summary"]["explicit_errors"] == 1
    assert explicit["groups"] == audit_file(path)["groups"]
    assert explicit["groups"][0]["occurrences"][0]["raw"] == raw
    assert explicit["encoding"] == codecs.lookup(choice).name


@pytest.mark.parametrize(("data", "choice"), [
    (codecs.BOM_UTF16_LE + b"A\x00", "utf-16-be"),
    (codecs.BOM_UTF32_LE + b"A\x00\x00\x00", "utf-16-le"),
    (codecs.BOM_UTF8 + b"hello", "cp1252"),
    (codecs.BOM_UTF32_BE + b"\x00\x00\x00A", "utf-32-le"),
])
def test_conflicting_bom_is_reported(case_dir, data, choice):
    path = case_dir / "conflict.txt"
    path.write_bytes(data)
    with pytest.raises(ValueError, match="(?i)byte-order mark"):
        audit_file(path, choice)


@pytest.mark.parametrize(("marker", "choice"), [
    (codecs.BOM_UTF8, "utf-8"),
    (codecs.BOM_UTF16_BE, "utf-16-be"),
    (codecs.BOM_UTF32_LE, "utf-32-le"),
])
def test_invalid_payload_after_matching_bom(case_dir, marker, choice):
    path = case_dir / "invalid.txt"
    path.write_bytes(marker + b"\xff")
    with pytest.raises(UnicodeDecodeError):
        audit_file(path, choice)


def test_missing_resource_and_content_references(case_dir):
    path = case_dir / "locations.txt"
    message = (
        "Missing file: gfx/a.dds referenced in file: interface/a.gfx line: 7"
        r" and file: C:\mod files\unit data.txt near line: 12"
        " and file: 'events/a b.txt' line: 20"
    )
    path.write_text("[03:00:00][gfx.cpp:91]: " + message, encoding="utf-8")
    group, = audit_file(path)["groups"]
    assert group["message"] == message
    assert group["inferred_category"] == "missing_asset"
    assert (group["source_file"], group["source_line"]) == ("gfx.cpp", 91)
    assert group["content_locations"] == [
        {"file": "interface/a.gfx", "line": 7},
        {"file": r"C:\mod files\unit data.txt", "line": 12},
        {"file": "events/a b.txt", "line": 20},
    ]


@pytest.mark.parametrize("separator", [",", " ,", ", ", " , ", "\t", "\t,\t"])
def test_content_reference_separator(case_dir, separator):
    path = case_dir / "separator.txt"
    path.write_text(f'[03:00:00][gfx.cpp:91]: file: "events/a.txt"{separator}line: 7')
    assert audit_file(path)["groups"][0]["content_locations"] == [
        {"file": "events/a.txt", "line": 7}
    ]
