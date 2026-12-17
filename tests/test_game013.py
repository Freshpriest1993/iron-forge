from collections import Counter
import pytest
from ironforge.focus_layout import layout
from ironforge.project import scan_project


def parse(root, text):
    folder = root / "common/national_focus"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "map.txt").write_text("focus_tree = {\n" + text + "\n}")
    return scan_project(root)


def graph(project):
    return layout(project.focuses, Counter(n.name for n in project.focuses))


TREE = """focus = { id = ROOT x = 2 y = 0 completion_reward = { x = 8 } }
focus = { id = LEFT x = -1 y = 1 relative_position_id = ROOT prerequisite = { focus = ROOT } }
focus = { id = RIGHT x = 1 y = 1 relative_position_id = ROOT mutually_exclusive = { focus = LEFT } }
focus = { id = END x = 1 y = 1 relative_position_id = LEFT prerequisite = { focus = RIGHT focus = LEFT } }"""


def test_layout(case_dir):
    project = parse(case_dir, TREE)
    coords, edges, warnings = graph(project)
    assert coords == {0: (2, 0), 1: (1, 1), 2: (3, 1), 3: (2, 2)}
    assert edges == [(0, 1, "require"), (1, 2, "exclude"), (2, 3, "any"), (1, 3, "any")]
    assert not any(warnings)
    assert project.focuses[1].line == project.focuses[1].end == 3


def test_cycles_and_anchor_failure(case_dir):
    project = parse(case_dir, """
    focus = { id = A x = 0 y = 1 relative_position_id = B prerequisite = { focus = B } }
    focus = { id = B x = 1 y = 1 relative_position_id = A prerequisite = { focus = A } }
    focus = { id = C x = 2 y = 1 relative_position_id = MISSING }
    """)
    coords, edges, warnings = graph(project)
    assert len(set(coords.values())) == 3
    assert all("Possible prerequisite cycle" in w for w in warnings[:2])
    assert "Unresolved position anchor: MISSING" in warnings[2]


def test_overlaps_and_duplicates(case_dir):
    project = parse(case_dir, TREE + """
    focus = { id = END x = 2 y = 2 }
    focus = { id = EXTRA x = @var y = 0 prerequisite = { focus = END } }
    """)
    coords, edges, warnings = graph(project)
    assert len(set(coords.values())) == 6
    assert all("Duplicate ID in project" in w for w in warnings[3:5])
    assert "Ambiguous target: END" in warnings[5]


def test_external_target(case_dir):
    parse(case_dir, TREE)
    (case_dir / "common/national_focus/external.txt").write_text("shared_focus = { id = EXTRA x = 0 y = 0 }")
    p = parse(case_dir, "focus = { id = A x = 1 y = 1 prerequisite = { focus = EXTRA focus = BAD } }")
    node, = [n for n in p.focuses if n.name == "A"]
    _, edges, warnings = layout([node], Counter(n.name for n in p.focuses))
    assert not edges and warnings == [["Not found locally: BAD"]]


def test_long_chain(case_dir):
    text = "".join(f"focus = {{ id = F{i} x = 0 y = 1 relative_position_id = F{i-1} }}\n"
                   for i in range(1500, 0, -1)) + "focus = { id = F0 x = 0 y = 0 }"
    coords, _, warnings = graph(parse(case_dir, text))
    assert coords[0] == (0, 1500) and not any(warnings)


def test_focus_inspector(case_dir):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    from ironforge.focus_view import FocusView
    app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
    view = FocusView()
    p = parse(case_dir, TREE + "\nfocus = { id = CHECK }")
    view.load(p)
    view.query.setText("LEFT")
    view.find(False)
    assert view.source.toPlainText().startswith("LEFT ")
    assert "id = LEFT" in view.source.toPlainText()
    view.fit()
    view.find(True)
    assert "Missing or unsupported" in view.source.toPlainText()
    view.load(None)
    assert not view.cards and not view.source.toPlainText()
    assert not (case_dir / ".rotworks").exists()
    view.close()
