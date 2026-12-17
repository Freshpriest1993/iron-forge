"""Exercise real Qt widgets and worker transitions using an in-memory display."""
import json
from pathlib import Path
import threading
from time import monotonic

import pytest

pytest.importorskip("PySide6", reason="Install the desktop extra to run Qt integration tests")
from PySide6.QtCore import QThread
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from ironforge import desktop
from ironforge.audit import audit_file
from ironforge.report import render


FIXTURE = Path(__file__).parent / "fixtures" / "game_dates.txt"


@pytest.fixture(scope="module")
def app():
    instance = QApplication.instance() or QApplication(["rotworks-test", "-platform", "offscreen"])
    instance.setStyle("Fusion")
    return instance


def finish(window):
    deadline = monotonic() + 10
    while window.task is not None and monotonic() < deadline:
        QTest.qWait(10)
    assert window.task is None, "Qt did not finish the background operation"


@pytest.fixture
def window(app):
    widget = desktop.AuditWindow()
    widget.show()
    yield widget
    finish(widget)
    widget.close()
    widget.deleteLater()
    app.processEvents()


def test_picker_filters_and_occurrences(window, monkeypatch):
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: (str(FIXTURE), ""))
    window.open_button.click()
    finish(window)
    assert {key: value.text() for key, value in window.metrics.items()} == {
        "records": "8", "recognized": "7", "explicit_errors": "5", "unparsed": "1", "groups": "7",
    }
    assert window.table.model().rowCount() == 7
    window.search.setText("SAMPLE_WIDGET")
    window.category.setCurrentIndex(window.category.findData("unexpected_script_token"))
    window.severity.setCurrentIndex(window.severity.findData("error"))
    assert window.filtered.rowCount() == 2
    window.occurrence.setValue(2)
    assert window.evidence.toPlainText() == FIXTURE.read_text().splitlines()[2]
    assert "Log line 3" in window.position.text()
    assert window.locations.toPlainText() == "common/scripted_guis/demo panel.txt:7"
    window.table.selectRow(1)
    assert window.locations.toPlainText().endswith(":19")
    window.severity.setCurrentIndex(window.severity.findData("warning"))
    assert window.filtered.rowCount() == 0
    assert window.evidence.toPlainText() == window.locations.toPlainText() == ""
    assert window.export_button.isEnabled()


def test_excluded_group_cannot_be_selected_for_repair(window, case_dir):
    path = case_dir / "known.log"
    path.write_text('[20:15:32][no_game_date]: Error: "Unexpected token: context_type, near line: 6" '
                    'in file: "common/scripted_guis/COLDWAR_EB_contracts_scripted_gui.txt" near line: 6')
    window.analyze(path)
    finish(window)
    assert window.metrics["explicit_errors"].text() == "1"
    assert "0 explicit errors for review" in window.status.text()
    assert window.filtered.rowCount() == 0
    assert window.group is None and not window.review_button.isEnabled()


def test_worker_duplicate_guard_and_close(window, monkeypatch):
    started = threading.Event()
    release = threading.Event()
    calls = []
    def delayed(path, encoding):
        calls.append(QThread.currentThread() != window.thread())
        started.set()
        assert release.wait(4)
        return audit_file(path, encoding)
    monkeypatch.setattr(desktop, "audit_file", delayed)
    window.analyze(FIXTURE)
    try:
        assert started.wait(2)
        window.analyze(FIXTURE)
        assert not window.open_button.isEnabled() and window.progress.isVisible()
        assert not window.export_button.isEnabled()
        window.close()
        assert window.isVisible()
    finally:
        release.set()
    finish(window)
    assert calls == [True]
    assert not window.isVisible()


@pytest.mark.parametrize("failure", ["missing", "bad-encoding", "inaccessible"])
def test_failure_preserves_last_success(window, case_dir, failure, monkeypatch):
    window.analyze(FIXTURE)
    finish(window)
    old = window.audit
    path = case_dir / "broken.log"
    if failure == "bad-encoding":
        path.write_bytes(b"\xef\xbb\xbf\xff")
    if failure == "inaccessible":
        def denied(*args):
            raise PermissionError("Access denied")
        monkeypatch.setattr(desktop, "audit_file", denied)
    window.analyze(path)
    finish(window)
    assert "Could not analyze broken.log" in window.status.text()
    assert window.audit is old and window.source.text() == str(FIXTURE)
    assert window.open_button.isEnabled() and window.export_button.isEnabled()


def test_empty_and_cancel(window, case_dir, monkeypatch):
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: ("", ""))
    window.open_button.click()
    assert window.audit is None and not window.export_button.isEnabled()
    path = case_dir / "empty.log"
    path.touch()
    window.analyze(path)
    finish(window)
    assert "Empty log" in window.status.text()
    assert all(value.text() == "0" for value in window.metrics.values())
    assert not window.evidence.toPlainText()
    assert window.export_button.isEnabled()


@pytest.mark.parametrize("fmt", ["json", "text"])
def test_unicode_and_full_export_with_overwrite(window, case_dir, monkeypatch, fmt):
    source = case_dir / "unicode.log"
    message = "日本語 中文 Кириллица"
    source.write_text("[01:02:03][no_game_date]: Error: " + message, encoding="utf-16-le")
    window.encoding.setCurrentIndex(window.encoding.findData("utf-16-le"))
    window.analyze(source)
    finish(window)
    assert message in window.evidence.toPlainText()
    window.search.setText("no match")
    path = case_dir / "export"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **kw: (str(path), ""))
    window.choose_export(fmt)
    finish(window)
    assert path.read_bytes() == render(window.audit, fmt).encode("utf-8")
    if fmt == "json":
        assert json.loads(path.read_bytes())["summary"]["records"] == 1
    path.write_bytes(b"previous report")
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.No)
    window.choose_export(fmt)
    assert path.read_bytes() == b"previous report" and window.task is None
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)
    window.choose_export(fmt)
    finish(window)
    assert message in path.read_text(encoding="utf-8")


def test_export_protects_input_and_detects_changed_destination(case_dir):
    path = case_dir / "source.log"
    original = b"keep original"
    path.write_bytes(original)
    audit = audit_file(path)
    with pytest.raises(ValueError, match="input log"):
        desktop.export_report(audit, path, "json", desktop.file_identity(path))
    assert path.read_bytes() == original
    target = case_dir / "report.txt"
    target.write_bytes(b"created after dialog")
    with pytest.raises(FileExistsError, match="destination changed"):
        desktop.export_report(audit, target, "text", None)
    assert target.read_bytes() == b"created after dialog"


def test_resize_keeps_selection_and_controls(window):
    window.analyze(FIXTURE)
    finish(window)
    window.search.setText("sample_widget")
    window.occurrence.setValue(2)
    evidence = window.evidence.toPlainText()
    for _ in range(2):
        window.resize(825, 395)
        QTest.qWait(20)
        assert window.tabs.isVisible() and window.tabs.count() == 3
        window.open_inspector()
        assert window.tabs.currentWidget() is window.inspector
        window.resize(1200, 750)
        QTest.qWait(20)
        assert window.panes.isVisible() and not window.tabs.isVisible()
        assert window.inspector.isVisible() and window.results.isVisible() and window.categories.isVisible()
        assert window.evidence.toPlainText() == evidence
        assert window.occurrence.value() == 2 and window.filtered.rowCount() == 2
