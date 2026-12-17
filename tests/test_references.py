"""Known-answer source trees for the read-only playset inspector."""
import json
import subprocess

import pytest

from ironforge.references import Source, build_index, snapshot_sources


FOCUS = "common/national_focus/demo.txt"
EVENT = "events/demo.txt"
ALPHA = """focus_tree = {
 focus = {
  id = DEMO
  desc = "prerequisite = { focus = DEMO }"
  # focus = DEMO
  prerequisite = { focus = DEMO }
  mutually_exclusive = { focus = "DEMO" }
 }
}
"""
BETA = """shared_focus = {
 id = DEMO
 prerequisite = {
  focus = DEMO
  focus = OTHER
  focus = @dynamic
 }
}
"""
EVENTS = """country_event = {
 id = example.1
 desc = "country_event = example.1"
 immediate = {
  country_event = example.1
  news_event = { days = 1 id = "example.1" }
  country_event = example.10
  country_event = { id = event_target:caller }
 }
}
country_event = { id = example.10 }
"""


def put(root, name, content):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content.encode())


@pytest.fixture
def mods(case_dir):
    a, b = case_dir / "alpha", case_dir / "beta"
    put(a, FOCUS, ALPHA)
    put(b, FOCUS, BETA)
    put(a, EVENT, EVENTS)
    put(a, "descriptor.mod", 'name="Source Alpha"')
    return [Source("alpha", a), Source("beta", b)]


def snapshot(root):
    return {p.relative_to(root): p.read_bytes() if p.is_file() else None for p in root.rglob("*")}


def test_duplicate_focus_and_reversed_order(mods, case_dir):
    before = snapshot(case_dir)
    for sources in (mods, mods[::-1]):
        index = build_index(sources)
        seen = []
        for position, hit in index.matches("focus", "DEMO"):
            root = sources[position-1].root
            assert hit.file == FOCUS
            assert hit.excerpt == (root / FOCUS).read_text().splitlines()[hit.line-1]
            assert f"{hit.line:>6}  {hit.excerpt}" in hit.context
            seen.append((root.name, hit.role, hit.line))
        expected = [("alpha", "definition", 3), ("alpha", "reference", 6),
                    ("alpha", "reference", 7), ("beta", "definition", 2), ("beta", "reference", 4)]
        assert seen == (expected if sources == mods else expected[3:] + expected[:3])
        assert ("focus", "DEMO") in index.duplicates
    assert snapshot(case_dir) == before


def test_event_definition_and_calls(mods):
    index = build_index(mods)
    assert [(h.role, h.line) for _, h in index.matches("event", "example.1")] == [
        ("definition", 2), ("reference", 5), ("reference", 6)]
    assert [(h.role, h.line) for _, h in index.matches("event", "example.10")] == [
        ("reference", 7), ("definition", 11)]
    assert not index.matches("event", "example")
    assert not index.matches("focus", "demo")


def test_partial_sources_and_unresolved(mods, case_dir):
    put(mods[0].root, "events/broken.txt", 'country_event = { id = "unfinished')
    (mods[0].root / "events/binary.txt").write_bytes(b"\x00test")
    index = build_index([*mods, Source("missing", case_dir / "missing"), Source("mod/unknown.mod")])
    notes = "\n".join(index.notes)
    for fragment in ("missing", "unmapped", "broken.txt:1", "binary.txt", "@dynamic", "event_target:caller"):
        assert fragment in notes
    assert "not found in indexed sources" in index.describe("focus", "OTHER")
    assert len(index.matches("focus", "DEMO")) == 5


def test_snapshot_membership_and_order(case_dir):
    path = case_dir / "dlc_load.json"
    put(case_dir, path.name, '{"disabled_dlcs":[],"enabled_mods":["mod/ugc_23.mod","mod/local.mod"]}')
    initial = path.read_bytes()
    assert snapshot_sources(path) == [Source("mod/ugc_23.mod"), Source("mod/local.mod")]
    assert path.read_bytes() == initial
    for invalid in (None, {"enabled_mods": "mod/local.mod"}, {"enabled_mods":[13]}):
        path.write_text(json.dumps(invalid))
        with pytest.raises(ValueError):
            snapshot_sources(path)


def test_limit_scope_and_unsupported_forms(mods):
    put(mods[0].root, "common/national_focus/scopes.txt", """focus = {
 id = ONLY
 prerequisite = @alias
 completion_reward = { country_event = { days = 2 } }
 desc = { country_event = example.1 }
 completion_reward = { if = { focus = { id = ONLY } } }
}
""")
    put(mods[0].root, "interface/other.txt", "screen = { country_event = example.1 }")
    index = build_index(mods)
    assert len(index.matches("focus", "ONLY")) == 1
    assert len(index.matches("event", "example.1")) == 3
    assert any("@alias" in note for note in index.notes)
    assert any("(no direct id)" in note for note in index.notes)


def test_shared_paths_and_duplicate_folder_mapping(mods):
    index = build_index([*mods, Source("another label for alpha", mods[0].root)])
    assert index.shared_paths[FOCUS] == [(1, FOCUS), (2, FOCUS)]
    assert len(index.matches("focus", "DEMO")) == 5
    assert "already indexed at position 1" in index.status[2]


def test_inspection_excludes_directory_junction(mods, case_dir):
    outside = case_dir / "outside"
    put(outside, "hidden.txt", "country_event = { id = hidden.1 }")
    alias = mods[0].root / "events/redirect"
    subprocess.run(["cmd", "/d", "/c", "mklink", "/J", str(alias), str(outside)],
                   check=True, capture_output=True)
    before = (outside / "hidden.txt").read_bytes()
    try:
        index = build_index([*mods, Source("linked root", alias)])
        assert not index.matches("event", "hidden.1")
        assert "partial" in index.status[0] and index.status[2] == "unavailable"
        assert any("redirect" in note and "Linked" in note for note in index.notes)
        assert (outside / "hidden.txt").read_bytes() == before
    finally:
        alias.rmdir()
