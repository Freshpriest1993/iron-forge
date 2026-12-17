import codecs
from pathlib import Path
from time import monotonic

import pytest

pytest.importorskip("PySide6")
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QPushButton

from ironforge.audit import audit_file
from ironforge.desktop import AuditWindow
from ironforge.occurrence_review import OccurrenceReview
from ironforge.references import Source
from ironforge.repair_center import RepairCenter
from ironforge.transactions import apply


GUI = "common/scripted_guis"
LOC = "localisation/demo_l_english.yml"


def put(folder, name, data):
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def wait(task):
    end = monotonic() + 10
    while task.worker and monotonic() < end:
        QTest.qWait(10)
    assert not task.worker


@pytest.fixture
def workspace(case_dir):
    app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
    log = put(case_dir, "error.log", (Path(__file__).parent / "fixtures/occurrence_review.txt").read_bytes())
    root = case_dir / "mod-A"
    put(root, "descriptor.mod", b'name="A"')
    for name in ("alpha.txt", "beta.txt"):
        sample = Path(__file__).parent / "fixtures/occurrence_mod" / GUI / name
        put(root, f"{GUI}/{name}", sample.read_text().replace("\n", "\r\n").encode())
    put(root, "common/national_focus/tree.txt", b"focus = { id = QA_FOCUS }\nfocus = { id = QA_FOCUS }\n")
    put(root, LOC, codecs.BOM_UTF8 * 2 + b'l_english:\r\n A:0 "x"\r\n A:0 "y"\n')
    window = AuditWindow()
    window.display_audit(audit_file(log))
    yield window, root, log
    window.close()
    app.processEvents()


def open_review(window, root, group, number=1, extra=()):
    window.source_setup = (root, (Source(root.name, root), *extra), "User-supplied order")
    dialog = OccurrenceReview(window, window.audit["groups"][group], number)
    wait(dialog.references)
    return dialog


def test_second_occurrence_round_trip(workspace, monkeypatch):
    window, root, log = workspace
    before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
    original = log.read_bytes()
    window.search.setText("context_type")
    window.severity.setCurrentText("Error")
    window.category.setCurrentIndex(window.category.findData("unexpected_script_token"))
    assert window.filtered.rowCount() == 2
    window.table.selectRow(1)
    window.occurrence.setValue(2)
    assert window.review_button.isEnabled()
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *args: str(root))

    def drive(dialog):
        dialog.choose.click()
        wait(dialog.references)
        assert "Occurrence 2 of 2 · Log line 3" in dialog.metadata.text()
        assert "08:00:03" in dialog.raw.toPlainText() and "beta.txt" in dialog.raw.toPlainText()
        dialog.inspect.click()
        assert str(root / GUI / "beta.txt") in dialog.context.toPlainText()
        mark, = dialog.context.extraSelections()
        assert mark.cursor.block().text() == "     3  context_type = BETA"
        assert "2 imported occurrences" in dialog.state.text()
        assert "Manual review required" in dialog.state.text()
        dialog.done_button.click()

    monkeypatch.setattr(OccurrenceReview, "exec", drive)
    window.review_occurrence()
    assert window.table.currentIndex().row() == 1 and window.occurrence.value() == 2
    assert window.group["count"] == 2 and window.search.text() == "context_type"
    assert (window.category.currentData(), window.severity.currentData()) == ("unexpected_script_token", "error")
    assert window.audit["summary"]["records"] == 8 and log.read_bytes() == original
    assert before == {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
    first = open_review(window, root, 0)
    assert "     2  context_type = ALPHA" in first.context.toPlainText()
    first.close()


def test_competing_sources_require_choice(workspace):
    window, root, _ = workspace
    beta = root.parent / "mod-B"
    put(beta, GUI + "/beta.txt", b"# second source\n# before\ncontext_type = OTHER\n")
    dialog = open_review(window, root, 1, extra=(Source("Second", beta),))
    assert not dialog.context.toPlainText() and not dialog.inspect.isEnabled()
    assert dialog.candidates.count() == 3 and "Choose source" in dialog.state.text()
    assert dialog.candidates.itemText(2).startswith(f"2. {beta}")
    dialog.candidates.setCurrentIndex(2)
    assert "     3  context_type = OTHER" in dialog.context.toPlainText()
    dialog.references.folders.setCurrentRow(1)
    dialog.references.move(-1)
    assert not dialog.context.toPlainText() and not dialog.inspect.isEnabled()
    dialog.close()


@pytest.mark.parametrize(("group", "reason"), [(3, "No content file"), (4, "not found"),
                                                (5, "line 18 is outside this 4-line file")])
def test_incomplete_location_evidence(workspace, group, reason, monkeypatch):
    window, root, _ = workspace
    dialog = open_review(window, root, group)
    assert reason in dialog.state.text() and dialog.browse.isEnabled()
    if group == 3:
        assert "Engine logging location · effect.cpp:99" in dialog.metadata.text()
        assert not dialog.inspect.isEnabled()
    if group == 5:
        assert "# after" in dialog.context.toPlainText() and not dialog.context.extraSelections()
    evidence = dialog.raw.toPlainText()
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(root / "descriptor.mod"), ""))
    dialog.browse.click()
    assert 'name="A"' in dialog.context.toPlainText() and dialog.raw.toPlainText() == evidence
    dialog.close()


def test_collision_cannot_offer_independent_bom_repair(workspace):
    window, root, log = workspace
    before = (root / LOC).read_bytes()
    dialog = open_review(window, root, 2)
    assert "collision" in dialog.raw.toPlainText()
    assert "Declared severity · error" in dialog.metadata.text()
    assert "No verified repair" in dialog.state.text()
    assert not any("repair" in b.text().lower() for b in dialog.findChildren(QPushButton))
    assert any(f.code == "encoding.double_utf8_bom" for f in dialog.references.index.projects[1].findings)
    assert (root / LOC).read_bytes() == before and not (root / ".rotworks").exists()
    dialog.close()


def test_duplicate_occurrence_opens_reference_lookup(workspace):
    window, root, _ = workspace
    dialog = open_review(window, root, 6)
    dialog.ids.click()
    assert dialog.references.symbol.currentData() == ("focus", "QA_FOCUS")
    assert dialog.references.rows.count() == 2
    dialog.references.back_button.click()
    assert dialog.pages.currentIndex() == 0 and "tree.txt" in dialog.raw.toPlainText()
    dialog.close()


def test_file_mentioned_without_line(workspace):
    window, root, log = workspace
    separate = put(log.parent, "filename-only.log",
                   b'[08:00:01][no_game_date]: Error: Could not open file: "descriptor.mod"')
    window.display_audit(audit_file(separate))
    dialog = open_review(window, root, 0)
    assert "without a reported line" in dialog.state.text()
    assert 'name="A"' in dialog.context.toPlainText() and not dialog.context.extraSelections()
    assert not window.group["content_locations"]
    dialog.close()


def test_session_reuses_one_scan_then_rescans_or_switches(workspace, monkeypatch):
    from ironforge import references

    window, root, _ = workspace
    baseline_scan = references.scan_project
    roots = []

    def counted(folder):
        roots.append(folder)
        return baseline_scan(folder)

    monkeypatch.setattr(references, "scan_project", counted)
    a = open_review(window, root, 0)
    assert "     2  context_type = ALPHA" in a.context.toPlainText()
    snapshot = a.references.index
    window.remember_sources(a.references)
    a.done_button.click()
    b = OccurrenceReview(window, window.audit["groups"][1], 2)
    assert b.references.worker is None and b.references.index is snapshot
    assert "     3  context_type = BETA" in b.context.toPlainText()
    assert roots == [root] and window.index_session.scans == 1
    b.rescan.click()
    wait(b.references)
    assert roots == [root, root] and b.references.index is not snapshot
    other = root.parent / "other"
    put(other, GUI + "/beta.txt", b"# other\n# before\ncontext_type = OTHER")
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *args: str(other))
    b.choose.click()
    wait(b.references)
    assert "     3  context_type = OTHER" in b.context.toPlainText()
    assert roots == [root, root, other] and window.index_session.scans == 3
    b.close()


def test_repair_and_rollback_refresh_session_index(workspace, monkeypatch):
    window, root, _ = workspace
    initial = open_review(window, root, 2)
    original_index = initial.references.index
    initial.close()
    center = RepairCenter(window)
    center.scan(root)
    wait(center)
    bom = "encoding.double_utf8_bom"
    center.findings.setCurrentRow(next(i for i, f in enumerate(center.project.findings) if f.code == bom))
    monkeypatch.setattr(center, "confirm", lambda text: True)
    center.apply_selected()
    wait(center)
    repaired = open_review(window, root, 2)
    assert repaired.references.index is not original_index
    assert not any(f.code == bom for f in repaired.references.index.projects[1].findings)
    assert repaired.references.index.scan_count == 0  # Reuse the post-write scan.
    repaired.close()
    center.records.setCurrentRow(0)
    center.rollback_selected()
    wait(center)
    restored = open_review(window, root, 2)
    assert any(f.code == bom for f in restored.references.index.projects[1].findings)
    assert restored.references.index.scan_count == 0
    restored.close()
    center.close()


def test_project_repair_invalidated_and_single_use(workspace, monkeypatch):
    window, root, log = workspace
    original_log = log.read_bytes()
    target = root / LOC
    original = target.read_bytes()
    center = RepairCenter(window)

    def preview():
        center.scan(root)
        wait(center)
        row = next(i for i, f in enumerate(center.project.findings) if f.code == "encoding.double_utf8_bom")
        center.findings.setCurrentRow(row)
        return center.plan

    preview()
    monkeypatch.setattr(center, "confirm", lambda message: False)
    center.apply_selected()
    assert target.read_bytes() == original and not (root / ".rotworks").exists()
    changed = original + b"# later edit"
    target.write_bytes(changed)
    monkeypatch.setattr(center, "confirm", lambda message: True)
    center.apply_selected()
    assert "Stale file" in center.status.text() and center.plan is None and not center.accept.isEnabled()
    assert target.read_bytes() == changed
    plan = preview()
    project = center.project
    center.apply_selected()
    wait(center)
    assert target.read_bytes() == changed[3:] and "Edited — awaiting game test" in center.status.text()
    with pytest.raises(ValueError, match="Stale file"):
        apply(project, plan, approved=True)
    center.records.setCurrentRow(0)
    center.rollback_selected()
    wait(center)
    assert target.read_bytes() == changed and log.read_bytes() == original_log
    center.close()
