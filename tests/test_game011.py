import pytest
from ironforge.dependencies import components
from ironforge.references import Source, build_index


def write(root, path, body):
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(body, encoding="utf-8")


@pytest.fixture
def sources(case_dir):
    mod = case_dir / "mod"
    write(mod, "common/national_focus/a.txt", """
    focus_tree = {
        focus = {
            prerequisite = { focus = B focus = C }
            prerequisite = { focus = absent }
            completion_reward = { country_event = { id = demo.1 } }
            id = A
        }
        focus = { id = B prerequisite = { focus = A } }
        focus = { id = C mutually_exclusive = { focus = A } }
    }""")
    write(mod, "events/e.txt", """
    country_event = { id = demo.1 option = { country_event = demo.2 } }
    country_event = { immediate = { country_event = { id = demo.1 } } id = demo.2 }
    country_event = { id = demo.3 desc = { country_event = demo.4 } }
    """)
    return [Source("Example", mod)]


def test_groups_and_owners(sources):
    index = build_index(sources, keep_projects=False)
    assert len(index.links) == 8
    links = {l.hit.value: l for l in index.links if l.hit.owner == ("focus", "A")}
    assert links["B"].alternatives == links["C"].alternatives == 2
    assert links["absent"].alternatives == 1 and links["absent"].status == "Missing"
    assert links["demo.1"].target == ("event", "demo.1")
    assert not index.projects


def test_cycles_exclude_exclusions(sources):
    links = build_index(sources).links
    assert {(l.hit.owner[1], l.hit.value) for l in links if l.cycle} == {
        ("A", "B"), ("B", "A"), ("demo.1", "demo.2"), ("demo.2", "demo.1")}


def test_cross_source_and_duplicate(sources, case_dir):
    other = case_dir / "other"
    write(other, "common/national_focus/b.txt", "focus = { id = absent } focus = { id = B }")
    links = build_index(sources + [Source("Other", other)]).links
    assert next(l for l in links if l.hit.value == "absent").status == "Resolved"
    assert next(l for l in links if l.hit.value == "B").status == "Ambiguous"
    assert not any(l.cycle and l.hit.kind == "focus" for l in links)


def test_iterative_graph():
    graph = {i: [i+1] for i in range(4000)}
    graph[4000] = [3999]
    groups = components(graph)
    assert groups[3999] == groups[4000] != groups[3998]


def test_self_and_dynamic(case_dir):
    write(case_dir, "events/a.txt", "country_event = { id = a.1 immediate = { country_event = a.1 country_event = $ID$ } }")
    index = build_index([Source("A", case_dir)])
    link, = index.links
    assert link.cycle and index.notes


def test_dependency_ui(sources):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    from ironforge.desktop import AuditWindow
    from ironforge.reference_view import ReferenceView
    app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
    parent = AuditWindow()
    view = ReferenceView(parent)
    view.reset(sources[0].root)
    view.show_index(build_index(sources))
    page = view.dependencies
    page.scope.setCurrentIndex(1)
    assert page.model.rowCount() == 1
    assert "absent" in page.context.toPlainText()
    page.owner.click()
    assert view.symbol.currentData() == ("focus", "A")
    page.target.click()
    assert view.symbol.currentData() == ("focus", "absent")
    page.scope.setCurrentIndex(3)
    page.query.setText("demo.2")
    assert page.model.rowCount() == 2
    view.invalidate()
    assert page.model.rowCount() == 0 and not page.target.isEnabled()
    parent.close()
