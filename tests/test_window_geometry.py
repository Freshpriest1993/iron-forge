"""Exercise Qt startup in an isolated process for each monitor/DPI configuration."""
import json
import os
from pathlib import Path
import subprocess
import sys
from time import monotonic

import pytest

pytest.importorskip("PySide6")
from PySide6.QtGui import QCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from ironforge.desktop import AuditWindow
from ironforge.occurrence_review import OccurrenceReview


ROOT = Path(__file__).resolve().parents[1]


def check_display(config, width, scale):
    app = QApplication(["geometry-test", "-platform", f"offscreen:configfile={config}"])
    app.setStyle("Fusion")
    screens = {screen.name(): screen for screen in app.screens()}
    primary, target = screens['primary'], screens['target']
    QCursor.setPos(target.geometry().center())
    assert app.screenAt(QCursor.pos()) == target
    assert abs(target.devicePixelRatio() - scale) < 0.01
    area = target.availableGeometry()
    assert abs(area.width() - width / scale) <= 1
    window = AuditWindow()
    window.move(primary.geometry().right() + 900, -5000)
    window.show_on_active_screen()
    app.processEvents()
    assert window.screen() == target
    frame = window.frameGeometry()
    assert area.contains(frame), (area, frame)
    assert (area.center() - frame.center()).manhattanLength() <= 2, (area, frame)
    window.analyze(ROOT / "tests/fixtures/game_dates.txt")
    deadline = monotonic() + 5
    while window.task and monotonic() < deadline:
        QTest.qWait(10)
    assert window.open_button.isVisible() and window.export_button.isEnabled()
    for button in (window.open_button, window.export_button):
        assert button.visibleRegion().contains(button.rect().center())
    assert window.body.horizontalScrollBar().maximum() == 0
    for page, controls in (
        (window.results, [window.search, window.severity, window.category, window.table]),
        (window.inspector, [window.occurrence, window.evidence, window.locations]),
        (window.categories, [window.categories]),
    ):
        if window.compact:
            window.tabs.setCurrentWidget(page)
            QTest.qWait(20)  # Let the new page and its enclosing scrollbar lay out.
        for widget in controls:
            window.body.ensureWidgetVisible(widget)
            app.processEvents()
            assert not widget.visibleRegion().isEmpty(), widget.accessibleName()
    assert window.evidence.toPlainText() and window.table.model().rowCount() == 7
    review = OccurrenceReview(window, window.group, 1)
    review.show()
    QTest.qWait(20)
    assert area.contains(review.frameGeometry())
    for button in (review.choose, review.done_button):
        assert button.visibleRegion().contains(button.rect().center())
    review.close()

    # A restored normal window may refer to a disconnected or rearranged monitor.
    window.move(area.left() - 400, area.top() - 80)
    window.fit_to_work_area(area)
    assert area.contains(window.frameGeometry())
    old = window.frameGeometry()
    window.fit_to_work_area(area)
    assert window.frameGeometry() == old
    window.close()


@pytest.mark.parametrize(("width", "height"), [(1280, 720), (1366, 768), (1920, 1080), (2560, 1440)])
@pytest.mark.parametrize("scale", [1, 1.25, 1.5])
def test_startup_and_accessibility(case_dir, width, height, scale):
    # Model a left-hand secondary monitor and reserve 48 logical pixels for a taskbar.
    config = case_dir / "display.json"
    config.write_text(json.dumps({"screens": [
        {"name": "primary", "width": 1920, "height": 1080},
        {"name": "target", "x": -width, "y": 32, "width": width,
         "height": height - round(48 * scale), "logicalDpi": round(96 * scale)},
    ]}))
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    for name in ("QT_SCALE_FACTOR", "QT_SCREEN_SCALE_FACTORS", "QT_FONT_DPI"):
        env.pop(name, None)
    result = subprocess.run(
        [sys.executable, "-B", __file__, str(config.relative_to(ROOT)), str(width), str(scale)],
        cwd=ROOT, env=env, capture_output=True, text=True, timeout=20,
    )
    assert result.returncode == 0, result.stderr


if __name__ == "__main__":
    check_display(sys.argv[1], int(sys.argv[2]), float(sys.argv[3]))
