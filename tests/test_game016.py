from dataclasses import replace
from time import monotonic, sleep
import json
import pytest

from ironforge.workspace import Workspace, SUFFIX, LIMIT, capture
from ironforge.references import Source


def test_unicode_and_unmapped(case_dir):
    path = case_dir / ("台灣" + SUFFIX)
    state = Workspace(case_dir, (Source("台灣", case_dir), Source("Unmapped")), language="")
    state.save(path)
    assert Workspace.read(path) == state
    assert "approved" not in path.read_text(encoding="utf8")


@pytest.mark.parametrize("changes", [
    {"version": 2}, {"project": "../outside"}, {"assets": "yes"}, {"zoom": float("nan")},
    {"sources": [{"root": "relative", "label": "X"}]}, {"approved": True},
    {"project": r"\\host\share\mod"}, {"page": 3},
])
def test_invalid(case_dir, changes):
    path = case_dir / ("demo" + SUFFIX)
    Workspace(case_dir, ()).save(path)
    raw = json.loads(path.read_text("utf8"))
    raw.update(changes)
    with pytest.raises(ValueError):
        Workspace.parse(json.dumps(raw).encode())


def test_write_failure_preserves_previous(case_dir, monkeypatch):
    path = case_dir / ("keep" + SUFFIX)
    state = Workspace(case_dir, ())
    state.save(path)
    def fail(*args):
        raise OSError("simulated write failure")
    monkeypatch.setattr("ironforge.workspace.os.replace", fail)
    with pytest.raises(OSError):
        replace(state, language="german").save(path)
    assert Workspace.read(path) == state
    assert not list(case_dir.glob("*.tmp"))
    with pytest.raises(ValueError):
        Workspace.parse(b"x" * (LIMIT + 1))


def test_reopen_and_rescan(case_dir, monkeypatch):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication, QFileDialog
    from ironforge.desktop import AuditWindow
    from ironforge.repair_center import RepairCenter
    app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
    parent = AuditWindow()
    mod = case_dir / "mod"
    base = case_dir / "base"
    focuses = mod / "common/national_focus"
    focuses.mkdir(parents=True)
    (focuses / "a.txt").write_text("focus = { id = FIRST x = 1 y = 0 }")
    (focuses / "b.txt").write_text("focus = { id = A x = 0 y = 0 } focus = { id = B x = 1 y = 1 }")
    loc = base / "localisation"
    loc.mkdir(parents=True)
    text = loc / "french.yml"
    text.write_text('l_french:\n B: "Before"')
    path = case_dir / ("demo" + SUFFIX)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(path), ""))
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(path), ""))

    def wait(center):
        deadline = monotonic() + 10
        while center.worker and monotonic() < deadline:
            app.processEvents()
            sleep(.01)
        assert not center.worker and center.project, center.status.text()

    first = RepairCenter(parent)
    assert not first.save_config.isEnabled()
    first.scan(mod)
    wait(first)
    first.references.sources.extend([Source("Base", base), Source("Unmapped")])
    first.load_assets()
    wait(first)
    view = first.focus_map
    view.files.setCurrentIndex(1)
    view.select(1)
    view.language.setCurrentIndex(view.language.findData("french"))
    view.details_tabs.setCurrentIndex(1)
    view.canvas.zoom(1.5)
    first.save_config.click()
    saved = Workspace.read(path)
    assert saved.focus_id == "B" and saved.assets and saved.origins
    first.close()
    text.write_text('l_french:\n B: "After"')
    second = RepairCenter(parent)
    second.open_config.click()
    wait(second)
    assert capture(second) == saved
    assert second.focus_map.cards[1].title == "After"
    second.rescan.click()
    wait(second)
    assert capture(second) == saved
    base.rename(case_dir / "moved")
    second.open_config.click()
    wait(second)
    assert "Source unavailable" in second.references.coverage.toPlainText()
    assert second.focus_map.cards[1].title == "B"
    path.write_text("not a workspace")
    current = second.project
    second.open_config.click()
    assert second.project is current and "Could not open" in second.status.text()
    assert not (mod / ".rotworks").exists()
    second.close()
    parent.close()
