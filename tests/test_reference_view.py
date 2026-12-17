from threading import Event
from time import monotonic

import pytest

pytest.importorskip("PySide6")
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog

from ironforge.desktop import AuditWindow
from ironforge.repair_center import RepairCenter
from ironforge import reference_view
from test_references import mods, put, snapshot


def wait_for(check):
    deadline = monotonic() + 10
    while not check() and monotonic() < deadline:
        QTest.qWait(10)
    assert check()


@pytest.fixture
def center(mods):
    app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
    parent = AuditWindow()
    dialog = RepairCenter(parent)
    dialog.show()
    dialog.scan(mods[0].root)
    wait_for(lambda: dialog.worker is None)
    yield dialog
    wait_for(lambda: not dialog.references.worker and not dialog.worker)
    dialog.close()
    parent.close()
    app.processEvents()


def test_reference_filters_evidence_and_order(center, mods, case_dir, monkeypatch):
    view = center.references
    before = snapshot(case_dir)
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *args: str(mods[1].root))
    center.tabs.setCurrentWidget(view)
    view.add_folder()
    view.build.click()
    wait_for(lambda: view.worker is None)
    assert view.symbol.currentData() == ("focus", "DEMO")
    assert "2 definitions · 3 references" in view.count.text()
    assert view.rows.count() == 5
    view.role.setCurrentText("reference")
    view.origin.setCurrentIndex(2)
    assert view.rows.count() == 1
    assert "beta · reference · common/national_focus/demo.txt:4" in view.rows.item(0).text()
    assert "     4    focus = DEMO" in view.evidence.toPlainText()
    view.folders.setCurrentRow(1)
    view.move(-1)
    assert view.rows.count() == 0 and not view.evidence.toPlainText()
    view.start()
    wait_for(lambda: view.worker is None)
    assert view.rows.item(0).text().startswith("1. beta")
    assert view.rows.count() == 5
    assert snapshot(case_dir) == before


def test_finding_round_trip_and_switch_project(center, mods, monkeypatch):
    # A second local event declaration produces a Repair Center finding.
    put(mods[0].root, "events/other.txt", "news_event = { id = example.1 }")
    center.scan(mods[0].root)
    wait_for(lambda: not center.worker)
    row = next(i for i, f in enumerate(center.project.findings) if f.code == "duplicate.event")
    center.findings.setCurrentRow(row)
    center.tabs.setCurrentIndex(1)
    original = center.preview.toPlainText()
    view = center.references
    release = Event()
    real = reference_view.build_index

    def delayed(sources, progress):
        progress("Waiting on synthetic source")
        if not release.wait(5):
            raise RuntimeError("Test worker timed out")
        return real(sources, progress)

    monkeypatch.setattr(reference_view, "build_index", delayed)
    center.inspect_button.click()
    try:
        task = view.worker
        wait_for(lambda: "Waiting on synthetic" in view.message.text())
        view.start()
        center.scan(mods[1].root)
        assert view.worker is task and center.worker is None
        assert not center.choose.isEnabled() and not center.rescan.isEnabled()
    finally:
        release.set()
    wait_for(lambda: not view.worker)
    assert view.symbol.currentData() == ("event", "example.1")
    assert view.rows.count() == 4
    view.back_button.click()
    assert center.tabs.currentIndex() == 1 and center.findings.currentRow() == row
    assert center.preview.toPlainText() == original
    center.scan(mods[1].root)
    assert view.index is None and view.evidence.toPlainText() == ""
    wait_for(lambda: not center.worker)
    assert len(view.sources) == 1 and view.sources[0].root == mods[1].root


def test_import_map_and_incomplete_coverage(center, mods, case_dir, monkeypatch):
    path = case_dir / "dlc_load.json"
    path.write_text('{"enabled_mods":["mod/missing.mod","mod/alpha.mod"]}')
    view = center.references
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(path), "JSON"))
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *args: str(mods[0].root))
    view.import_snapshot()
    view.folders.setCurrentRow(1)
    view.map_folder()
    view.start()
    wait_for(lambda: not view.worker)
    assert "Snapshot" in view.order_label.text()
    assert "unmapped" in view.folders.item(0).text()
    assert "Source Alpha" in view.folders.item(1).text()
    assert "1. mod/missing.mod" in view.coverage.toPlainText()
    view.inspect("focus", "NOT_PRESENT")
    assert "not found in indexed sources" in view.count.text() and not view.rows.count()
    path.write_text("{")
    view.import_snapshot()
    assert "Snapshot unreadable" in view.message.text()
    assert view.index and view.folders.count() == 2
