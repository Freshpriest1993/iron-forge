from codecs import BOM_UTF8
from time import monotonic, sleep
import pytest

from ironforge.health import summarize
from ironforge.project import scan_project


@pytest.fixture
def sample(case_dir):
    (case_dir / "descriptor.mod").write_text('name="Dashboard"')
    loc = case_dir / "localisation/a_l_english.yml"
    loc.parent.mkdir()
    loc.write_bytes(BOM_UTF8 * 2 + b'l_english:\n KEY:0 "a"\n KEY:0 "b"\n BAD "missing"')
    event = case_dir / "events/demo.txt"
    event.parent.mkdir()
    event.write_text("country_event = { id = demo.1 immediate = { country_event = demo.3 "
                     "country_event = demo.3 country_event = $ID$ } }\ncountry_event = { id = demo.1 }")
    return case_dir


def test_health_summary(sample):
    project = scan_project(sample)
    groups = summarize(project)
    assert {k: len(v) for k, v in groups.items()} == {
        "Not found locally": 1, "Duplicate entries": 3, "Encoding": 1,
        "Repair candidates": 1, "Syntax": 1, "Coverage": 1}
    assert groups["Not found locally"][0].symbol == ("event", "demo.3")
    assert "2 use" in groups["Not found locally"][0].title
    assert groups["Encoding"] == groups["Repair candidates"]
    assert not (sample / ".rotworks").exists()


def test_no_repairs_without_descriptor(sample):
    (sample / "descriptor.mod").unlink()
    groups = summarize(scan_project(sample))
    assert groups["Encoding"] and not groups["Repair candidates"]


def test_clean(case_dir):
    assert not any(summarize(scan_project(case_dir)).values())


def test_health_navigation(sample):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    from ironforge.desktop import AuditWindow
    from ironforge.repair_center import RepairCenter
    app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
    parent = AuditWindow()
    center = RepairCenter(parent)
    page = center.health

    def wait():
        deadline = monotonic() + 10
        while (center.worker or center.references.worker) and monotonic() < deadline:
            app.processEvents()
            sleep(0.01)
        assert not center.worker and not center.references.worker

    center.scan(sample)
    wait()
    assert center.tabs.currentWidget() is page
    page.buttons["Encoding"].click()
    page.query.setText("no-such-file")
    assert not page.go.isEnabled()
    page.query.clear()
    page.go.click()
    assert center.tabs.currentWidget() is center.repair_page
    assert center.plan.classification == "Deterministic"
    center.tabs.setCurrentWidget(page)
    page.buttons["Not found locally"].click()
    page.go.click()
    wait()
    assert center.references.symbol.currentData() == ("event", "demo.3")
    assert center.references.rows.count() == 2
    (sample / "events/demo.txt").write_text("country_event = { id = demo.3 }")
    center.scan(sample)
    wait()
    assert not page.groups["Not found locally"]
    assert not (sample / ".rotworks").exists()
    center.close()
    parent.close()
