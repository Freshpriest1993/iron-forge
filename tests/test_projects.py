from codecs import BOM_UTF8
from dataclasses import replace
import json
import os
from pathlib import Path
import subprocess

import pytest

from ironforge.project import inspect_lines, scan_project
from ironforge.project_paths import checked
from ironforge.references import build_index, Source
from ironforge.repair_rules import BOM_RULE, propose
from ironforge.transactions import apply, export_patch, history, rollback


NAME = "localisation/english/demo_l_english.yml"
ORIGINAL = BOM_UTF8 * 2 + 'l_english:\r\n DEMO:0 "雪  $NAME$"\n LAST:0 "fin"'.encode()


def make_mod(root):
    path = root / NAME
    path.parent.mkdir(parents=True)
    path.write_bytes(ORIGINAL)
    (root / "descriptor.mod").write_text('name="Demo"\nsupported_version="1.*"\n')
    return path


def review(root):
    project = scan_project(root)
    finding = next(f for f in project.findings if f.code == BOM_RULE)
    return project, propose(project, finding)


def test_scan_resolve_and_inspect(case_dir):
    root = case_dir / "mod"
    make_mod(root)
    for name in ["common/a/demo.txt", "events/demo.txt", "gfx/new.dds"]:
        file = root / name
        file.parent.mkdir(parents=True)
        file.write_bytes(b"# fixture\n")
    launcher = root / "ugc_987.mod"
    launcher.write_text('name="Launcher"\npath="outside"\nremote_file_id="987"\n')
    p = scan_project(root)
    assert not (root / ".rotworks").exists()
    assert p.descriptors[launcher.name]["path"] == "outside"
    assert p.resolve(r"events\demo.txt")[1] == ["events/demo.txt"]
    assert p.resolve("demo.txt")[0].startswith("ambiguous")
    assert p.resolve("other/demo.txt")[0].startswith("missing")
    assert p.resolve("new.dds")[0].startswith("basename")
    assert p.resolve("mod/ugc_987.mod")[0] == "Workshop descriptor"
    assert p.resolve(str(case_dir / "elsewhere.txt"))[1] == []
    assert inspect_lines(p, NAME, 2).splitlines()[1].endswith(' DEMO:0 "雪  $NAME$"')
    assert "outside" in inspect_lines(p, NAME, 500)
    assert len(p.files) == 6


def test_duplicate_definitions_and_structure(case_dir):
    make_mod(case_dir)
    focuses = case_dir / "common/national_focus/demo.txt"
    focuses.parent.mkdir(parents=True)
    focuses.write_text('focus_tree = { focus = { id = ABC text = "# }" }\nshared_focus = { id = ABC } }')
    events = case_dir / "events/demo.txt"
    events.parent.mkdir()
    events.write_text("country_event = { id = d.1 immediate = { country_event = { id = d.1 } } }\n"
                      "# country_event = { id = d.1 }\nnews_event = { id = d.1 }\n}\nopen = {")
    p = scan_project(case_dir)
    assert [f.line for f in p.findings if f.code == "duplicate.event"] == [1, 3]
    assert [f.line for f in p.findings if f.code == "duplicate.focus"] == [1, 2]
    assert [f.line for f in p.findings if f.code == "syntax.brace"] == [4, 5]
    assert all(propose(p, f).classification == "Assisted" for f in p.findings if f.code.startswith("duplicate"))


def test_log_review_no_implicit_edits(case_dir):
    path = make_mod(case_dir)
    group = {"inferred_category":"unexpected_script_token", "message":"Unexpected token: demo",
             "content_locations":[{"file":NAME, "line":2}, {"file":"events/absent.txt", "line":9}]}
    p = scan_project(case_dir, {"groups":[group]})
    found, missing = [f for f in p.findings if f.code.startswith("log.")]
    assert (found.file, found.line) == (NAME, 2)
    assert not missing.file and "missing locally" in missing.evidence
    plan = propose(p, found)
    assert plan.classification == "Manual investigation" and not plan.patch()
    assert path.read_bytes() == ORIGINAL and not (case_dir / ".rotworks").exists()


@pytest.mark.parametrize("name", ["../escape", "events/../../escape", r"C:\escape", r"\\server\share\f",
                                   "file:stream", ".git/config", "events/NUL.txt", "events/dir. /f"])
def test_reject_unsafe_paths(case_dir, name):
    with pytest.raises(ValueError):
        checked(case_dir, name)


@pytest.mark.parametrize(("prefix", "body"), [
    (BOM_UTF8, b"l_english:\n"), (BOM_UTF8 * 3, b"l_english:\n"),
    (BOM_UTF8 * 2, b"l_french:\n"), (BOM_UTF8 * 2, b"l_english:\n\xff"),
    (b"", b"l_english:\n"), (BOM_UTF8 * 2, b"l_english:\n\x00"),
])
def test_no_unverified_encoding_edits(case_dir, prefix, body):
    path = make_mod(case_dir)
    path.write_bytes(prefix + body)
    assert all(f.code != BOM_RULE for f in scan_project(case_dir).findings)


def test_apply_export_backup_and_rollback(case_dir):
    source = make_mod(case_dir)
    p, plan = review(case_dir)
    assert plan.before == ORIGINAL and plan.after == ORIGINAL[3:]
    assert plan.patch().startswith(f"--- a/{NAME}\n+++ b/{NAME}\n")
    with pytest.raises(PermissionError):
        apply(p, plan)
    assert not (case_dir / ".rotworks").exists()
    patch = export_patch(p, plan, approved=True)
    assert patch.read_bytes() == plan.patch().encode() and source.read_bytes() == ORIGINAL
    entry = apply(p, plan, approved=True)
    assert source.read_bytes() == ORIGINAL[3:]
    assert (case_dir / ".rotworks" / entry["id"] / "original.bin").read_bytes() == ORIGINAL
    reopened = scan_project(case_dir)
    assert history(reopened) == [entry] and all(f.code != BOM_RULE for f in reopened.findings)
    with pytest.raises(PermissionError):
        rollback(reopened, entry)
    restored = rollback(reopened, entry, approved=True)
    assert restored["status"] == "rolled back"
    assert source.read_bytes() == ORIGINAL
    with pytest.raises(ValueError, match="Already rolled back"):
        rollback(reopened, restored, approved=True)


def test_stale_tampered_or_foreign_plan(case_dir):
    a, b = case_dir / "a", case_dir / "b"
    src = make_mod(a)
    make_mod(b)
    p, plan = review(a)
    with pytest.raises(ValueError):
        apply(scan_project(b), plan, approved=True)
    with pytest.raises(ValueError):
        apply(p, replace(plan, after=b"arbitrary"), approved=True)
    src.write_bytes(ORIGINAL + b"\n")
    with pytest.raises(ValueError, match="Stale"):
        apply(p, plan, approved=True)
    assert src.read_bytes() == ORIGINAL + b"\n"


def test_rollback_refuses_later_edit_and_bad_backup(case_dir):
    src = make_mod(case_dir)
    p, plan = review(case_dir)
    tx = apply(p, plan, approved=True)
    src.write_bytes(b"new work")
    with pytest.raises(ValueError, match="Stale"):
        rollback(p, tx, approved=True)
    assert src.read_bytes() == b"new work"
    src.write_bytes(plan.after)
    backup = case_dir / ".rotworks" / tx["id"] / "original.bin"
    backup.write_bytes(ORIGINAL + b"!")
    with pytest.raises(ValueError, match="verification"):
        rollback(p, tx, approved=True)
    assert src.read_bytes() == plan.after


def test_hardlink_target_is_read_only(case_dir):
    src = make_mod(case_dir / "mod")
    os.link(src, case_dir / "alias.yml")
    p, plan = review(case_dir / "mod")
    with pytest.raises(ValueError, match="hard-linked"):
        apply(p, plan, approved=True)
    assert src.read_bytes() == ORIGINAL


@pytest.mark.parametrize("kind", ["source", "history", "selected root"])
def test_junction_boundary(case_dir, kind):
    root = case_dir / "mod"
    src = make_mod(root)
    p, plan = review(root)
    outside = case_dir / "sibling"
    outside.mkdir()
    if kind == "source":
        alias = src.parent
        src.rename(outside / src.name)
        alias.rmdir()
    elif kind == "history":
        alias = root / ".rotworks"
    else:
        alias = case_dir / "alias"
    subprocess.run(["cmd", "/d", "/c", "mklink", "/J", str(alias),
                    str(root if kind == "selected root" else outside)], check=True, capture_output=True)
    try:
        with pytest.raises(ValueError, match="Linked"):
            if kind == "selected root":
                scan_project(alias)
            else:
                apply(p, plan, approved=True)
        if kind == "source":
            assert (outside / src.name).read_bytes() == ORIGINAL
            assert NAME not in scan_project(root).files
        else:
            assert not list(outside.iterdir())
    finally:
        alias.rmdir()


def test_vanilla_and_workshop_inspection_only(case_dir):
    for root in (case_dir / "game", case_dir / "steamapps/workshop/content/394360/123"):
        make_mod(root)
        if root.name == "game":
            (root / "hoi4.exe").touch()
        p, plan = review(root)
        assert p.origin != "selected project" and plan.classification == "Assisted"
        with pytest.raises(ValueError):
            apply(p, plan, approved=True)
        assert not (root / ".rotworks").exists()


def test_project_identity_and_history_binding(case_dir):
    root = case_dir / "project"
    make_mod(root)
    p, plan = review(root)
    root.rename(case_dir / "previous")
    make_mod(root)
    with pytest.raises(ValueError, match="directory has changed"):
        apply(p, plan, approved=True)
    assert not (root / ".rotworks").exists()
    p, plan = review(root)
    entry = apply(p, plan, approved=True)
    manifest = root / ".rotworks" / entry["id"] / "record.json"
    manifest.write_text(json.dumps({**entry, "time": "changed"}))
    with pytest.raises(ValueError, match="since review"):
        rollback(p, entry, approved=True)
    assert (root / NAME).read_bytes() == plan.after


@pytest.mark.parametrize("after_replace", [False, True])
def test_interrupted_transaction_recovery(case_dir, monkeypatch, after_replace):
    from ironforge import transactions
    source = make_mod(case_dir)
    p, plan = review(case_dir)
    publish = transactions.replace
    def interrupt(path, data, verify=None):
        if path == source and not after_replace:
            raise OSError("simulated interruption")
        if path.name == "record.json" and json.loads(data)["status"] == "applied" and after_replace:
            raise OSError("simulated interruption")
        publish(path, data, verify)
    monkeypatch.setattr(transactions, "replace", interrupt)
    with pytest.raises(OSError, match="interruption"):
        apply(p, plan, approved=True)
    assert source.read_bytes() == (plan.after if after_replace else plan.before)
    pending, = history(p)
    assert pending["status"] == "prepared"
    monkeypatch.setattr(transactions, "replace", publish)
    rollback(p, pending, approved=True)
    assert source.read_bytes() == ORIGINAL


def test_two_writers_are_serialized(case_dir):
    from ironforge.transactions import store
    src = make_mod(case_dir)
    p, plan = review(case_dir)
    with store(p), pytest.raises(OSError, match="Cannot lock"):
        apply(p, plan, approved=True)
    assert src.read_bytes() == ORIGINAL


def test_external_reference_kinds(case_dir):
    make_mod(case_dir)
    p = scan_project(case_dir)
    assert "vanilla" in p.resolve("C:/Steam/steamapps/common/Hearts of Iron IV/events/demo.txt")[0]
    assert "Workshop" in p.resolve("C:/Steam/steamapps/workshop/content/394360/123/events/demo.txt")[0]


def test_symbolic_link_target(case_dir):
    root = case_dir / "mod"
    src = make_mod(root)
    p, plan = review(root)
    outside = case_dir / "external.yml"
    src.rename(outside)
    try:
        src.symlink_to(outside)
    except OSError as exc:
        if getattr(exc, "winerror", None) == 1314:
            pytest.skip("Windows account lacks symbolic-link creation privilege")
        raise
    with pytest.raises(ValueError, match="Linked"):
        apply(p, plan, approved=True)
    assert any("Linked entry excluded" in note for note in build_index([Source("mod", root)]).notes)
    assert outside.read_bytes() == ORIGINAL


@pytest.mark.parametrize("ending", [b"\n", b"\r\n", b"\r"])
def test_export_is_an_applicable_unified_patch(case_dir, ending):
    source = make_mod(case_dir)
    before = BOM_UTF8 * 2 + ending.join([b"l_english:", b' DEMO:0 "ok"', b' END:0 "eof"'])
    source.write_bytes(before)
    subprocess.run(["git", "init", "-q", str(case_dir)], check=True)
    project, plan = review(case_dir)
    patch = export_patch(project, plan, approved=True)
    git = ["git", "-c", "core.autocrlf=false", "-c", f"safe.directory={case_dir.as_posix()}", "-C", str(case_dir), "apply"]
    subprocess.run([*git, "--check", str(patch)], check=True, capture_output=True)
    subprocess.run([*git, str(patch)], check=True, capture_output=True)
    assert source.read_bytes() == plan.after
