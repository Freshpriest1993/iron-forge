import codecs
from time import monotonic

import pytest

pytest.importorskip("PySide6")
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog

from ironforge.desktop import AuditWindow
from ironforge.repair_center import RepairCenter


def finish(center):
    deadline = monotonic() + 8
    while center.worker and monotonic() < deadline:
        QTest.qWait(10)
    assert center.worker is None and center.project is not None, center.status.text()


def test_review_reject_apply_export_rollback(case_dir, monkeypatch):
    app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
    parent = AuditWindow()
    path = case_dir / "localisation/demo_l_english.yml"
    path.parent.mkdir()
    initial = codecs.BOM_UTF8 * 2 + 'l_english:\r\n DEMO:0 "雪"\n'.encode()
    path.write_bytes(initial)
    (case_dir / "descriptor.mod").write_text('name="test"')
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *args: str(case_dir))
    center = RepairCenter(parent)
    center.show()
    center.choose.click()
    finish(center)
    assert center.plan.classification == "Deterministic" and "[UTF-8 BOM]" in center.preview.toPlainText()
    assert 'name = test' in center.metadata.toPlainText()
    center.files.setCurrentText("localisation/demo_l_english.yml")
    center.line.setValue(2)
    assert "雪" in center.source.toPlainText()
    center.reject_plan.click()
    assert not center.accept.isEnabled() and path.read_bytes() == initial
    assert not (case_dir / ".rotworks").exists()
    center.close()
    center = RepairCenter(parent)
    center.scan(case_dir)
    finish(center)
    center.export_selected()
    patch, = (case_dir / ".rotworks").glob("*.patch")
    assert patch.read_bytes() == center.plan.patch().encode()
    monkeypatch.setattr(center, "confirm", lambda message: False)
    center.apply_selected()
    assert path.read_bytes() == initial and center.records.count() == 0
    monkeypatch.setattr(center, "confirm", lambda message: True)
    center.apply_selected()
    finish(center)
    assert path.read_bytes() == initial[3:] and "validated" in center.status.text()
    center.records.setCurrentRow(0)
    center.rollback_selected()
    finish(center)
    assert path.read_bytes() == initial and "Rolled back and validated" in center.status.text()
    center.close()
    parent.close()
    app.processEvents()
