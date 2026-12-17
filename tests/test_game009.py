from codecs import BOM_UTF8
from time import monotonic, sleep
import pytest

from ironforge import batches as b
from ironforge.project import scan_project
from ironforge.repair_rules import propose, BOM_RULE


@pytest.fixture
def example(case_dir):
    (case_dir / "descriptor.mod").write_text('name="Batch"')
    folder = case_dir / "localisation"
    folder.mkdir()
    for key in "abc":
        (folder / f"{key}_l_english.yml").write_bytes(
            BOM_UTF8 * 2 + f'l_english:\r\n {key}:0 "{key}"\r\n'.encode())
    project = scan_project(case_dir)
    return project, [propose(project, f) for f in project.findings if f.code == BOM_RULE]


def check(project, plans, repaired=0):
    for i, plan in enumerate(plans):
        assert (project.root / plan.finding.file).read_bytes() == (plan.after if i < repaired else plan.before)


def test_batch_permissions_and_duplicates(example):
    project, plans = example
    with pytest.raises(PermissionError):
        b.apply_batch(project, plans)
    for group in ([], plans * 2):
        with pytest.raises(ValueError):
            b.apply_batch(project, group, approved=True)
    assert not (project.root / ".rotworks").exists()


def test_subset_and_undo(example):
    project, plans = example
    record = b.apply_batch(project, plans[:2], approved=True)
    check(project, plans, 2)
    reopened = scan_project(project.root)
    assert b.batch_history(reopened) == [record]
    with pytest.raises(PermissionError):
        b.rollback_batch(reopened, record)
    b.rollback_batch(reopened, record, approved=True)
    check(project, plans)
    with pytest.raises(ValueError):
        b.rollback_batch(project, record, approved=True)


@pytest.mark.parametrize("problem", ["backup", "edit", "stale"])
def test_preflight(example, problem):
    project, plans = example
    path = project.root / plans[0].finding.file
    if problem == "stale":
        path.write_bytes(b"edited")
        with pytest.raises(ValueError):
            b.apply_batch(project, plans, approved=True)
        check(project, plans[1:])
        return
    record = b.apply_batch(project, plans, approved=True)
    if problem == "backup":
        path = project.root / ".rotworks" / record["id"] / "0.bin"
    path.write_bytes(b"edited")
    with pytest.raises(ValueError):
        b.rollback_batch(project, record, approved=True)
    assert path.read_bytes() == b"edited"
    check(project, plans[1:], 2)


@pytest.mark.parametrize("failure", [OSError, KeyboardInterrupt])
def test_interruption(example, monkeypatch, failure):
    project, plans = example
    real = b.tx.replace

    def fail(path, data, verify=None):
        if path == project.root / plans[1].finding.file and data == plans[1].after:
            raise failure("simulated interruption")
        real(path, data, verify)

    monkeypatch.setattr(b.tx, "replace", fail)
    with pytest.raises(failure):
        b.apply_batch(project, plans, approved=True)
    record, = b.batch_history(project)
    if failure == KeyboardInterrupt:
        assert record["status"] == "prepared"
        check(project, plans, 1)
        b.rollback_batch(scan_project(project.root), record, approved=True)
    else:
        assert record["status"] == "recovered"
    check(project, plans)


def test_batch_dialog(example, monkeypatch):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication, QDialog, QPlainTextEdit

    from ironforge.desktop import AuditWindow
    from ironforge.repair_center import RepairCenter
    app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
    project, plans = example
    parent = AuditWindow()
    center = RepairCenter(parent)

    def wait():
        end = monotonic() + 10
        while center.worker and monotonic() < end:
            app.processEvents()
            sleep(0.01)
        assert not center.worker and center.project, center.status.text()

    center.scan(project.root)
    wait()
    center.reject_selected()
    center.select_all_bom.click()
    previews = []

    def review(dialog):
        previews.append(dialog.findChild(QPlainTextEdit).toPlainText())
        return len(previews) == 2

    monkeypatch.setattr(QDialog, "exec", review)
    center.preview_batch()
    assert previews[0].count("SHA-256") == 2 and plans[0].finding.file not in previews[0]
    check(project, plans)
    center.preview_batch()
    wait()
    assert center.records.count() == 1, center.status.text()
    check(project, plans[1:], 2)
    center.records.setCurrentRow(0)
    monkeypatch.setattr(center, "confirm", lambda _: True)
    center.undo.click()
    wait()
    check(project, plans)
    center.close()


def test_rollback_retry(example, monkeypatch):
    project, plans = example
    record = b.apply_batch(project, plans, approved=True)
    real = b.tx.replace

    def fail(path, data, verify=None):
        if path == project.root / plans[1].finding.file:
            raise OSError("file in use")
        real(path, data, verify)

    with monkeypatch.context() as scoped:
        scoped.setattr(b.tx, "replace", fail)
        with pytest.raises(OSError, match="Recovery incomplete"):
            b.rollback_batch(project, record, approved=True)
    incomplete, = b.batch_history(project)
    assert incomplete["status"] == "recovering"
    b.rollback_batch(scan_project(project.root), incomplete, approved=True)
    check(project, plans)


def test_backup_failure_before_first_edit(example, monkeypatch):
    project, plans = example
    real = b.tx.write_new

    def fail(path, data):
        if path.name == "2.bin":
            raise OSError("no space")
        real(path, data)

    monkeypatch.setattr(b.tx, "write_new", fail)
    with pytest.raises(OSError, match="no space"):
        b.apply_batch(project, plans, approved=True)
    check(project, plans)
    assert not b.batch_history(project)


def test_large_windows_identity_in_history(example, monkeypatch):
    pytest.importorskip("PySide6")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    from ironforge import repair_center as ui
    from ironforge.desktop import AuditWindow

    app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
    project, plans = example
    parent = AuditWindow()
    center = ui.RepairCenter(parent)
    entry = dict(id="batch-" + "a" * 32, time="2026-12-17", status="applied",
                 identity=[16606724109789783857, 3377699720537737],
                 files=[dict(file=plans[0].finding.file, before="a"*64, after="b"*64)])
    monkeypatch.setattr(ui, "batch_history", lambda project: [entry])
    center.scan(project.root)
    end = monotonic() + 10
    while center.worker and monotonic() < end:
        app.processEvents()
        sleep(0.01)
    assert not center.worker
    center.records.setCurrentRow(0)
    assert center.records.currentItem().data(Qt.UserRole) == entry["id"]
    assert center.selected_record() is entry
    received = []
    monkeypatch.setattr(center, "confirm", lambda _: True)
    monkeypatch.setattr(center, "run_batch", lambda op, value, msg: received.append(value))
    center.undo.click()
    assert received == [entry]
    assert received[0]["identity"][0] == 16606724109789783857
    center.close()
