from time import monotonic, sleep
import pytest
from ironforge.asset_sources import inherit
from ironforge.project import scan_project
from ironforge.references import Source


def put(root, name, text):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def layers(case_dir):
    mod, parent, game = [case_dir / name for name in ("Mod", "Parent", "Game")]
    put(mod, "common/national_focus/demo.txt", "focus = { id = A icon = GFX_A x = 0 y = 0 }")
    put(mod, "localisation/m.yml", 'l_english:\n A: "Local"\n')
    put(parent, "localisation/p.yml", 'l_english:\n A: "Parent"\n A_desc: "Inherited"\n')
    put(game, "localisation/g.yml", 'l_english:\n A_desc: "Base"\n')
    put(game, "interface/goals.gfx", 'spriteType = { name = "GFX_A" textureFile = "gfx/a.dds" }')
    put(parent, "gfx/a.dds", "placeholder")
    return scan_project(mod), [Source("Parent", parent), Source("Game", game)]


def test_independent_sources(layers):
    p, sources = layers
    node, = p.focuses
    overlay = inherit(p, sources)
    assert overlay.label(node, "english") == ("Local", "Inherited")
    assert overlay.texture(node) == "gfx/a.dds"
    assert overlay.texture_source(node).root == sources[0].root
    evidence = overlay.provenance(node, "english")
    assert "Name  /  Selected project" in evidence and "Sprite  /  2. Game" in evidence
    assert "Texture  /  1. Parent" in evidence
    assert p.assets.label(node, "english") == ("Local", "")
    assert not any((s.root / ".rotworks").exists() for s in sources)


def test_order_and_same_folder(layers):
    p, sources = layers
    overlay = inherit(p, [*reversed(sources), *sources, Source("Same", p.root)])
    assert len(overlay.sources) == 3
    assert overlay.label(p.focuses[0], "english") == ("Local", "Base")


def test_missing_sources(layers):
    p, sources = layers
    overlay = inherit(p, [Source("Unmapped"), Source("Missing", p.root / "absent"), *sources])
    assert len(overlay.notes) == 2
    assert overlay.label(p.focuses[0], "english")[1] == "Inherited"


def test_ambiguous_does_not_fall_through(layers):
    p, sources = layers
    put(p.root, "localisation/conflict.yml", 'l_english:\n A: "Different"\n')
    overlay = inherit(scan_project(p.root), sources)
    assert overlay.label(p.focuses[0], "english")[0] == "A"
    assert "conflicting definitions" in overlay.provenance(p.focuses[0], "english")


def test_traversal_not_resolved(layers):
    p, sources = layers
    put(sources[0].root, "interface/unsafe.gfx",
        'spriteType = { name = "GFX_A" textureFile = "../Parent/gfx/a.dds" }')
    assert inherit(p, sources).texture(p.focuses[0]) is None


def test_ui_and_invalidation(layers):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    from ironforge.desktop import AuditWindow
    from ironforge.repair_center import RepairCenter
    app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
    parent = AuditWindow()
    center = RepairCenter(parent)
    p, sources = layers

    def wait():
        deadline = monotonic() + 10
        while center.worker and monotonic() < deadline:
            app.processEvents()
            sleep(.01)
        assert not center.worker, center.status.text()

    center.scan(p.root)
    wait()
    view = center.focus_map
    view.sources_button.click()
    assert center.tabs.currentWidget() is center.references
    center.references.sources.extend(sources)
    center.references.invalidate(1)
    center.references.asset_button.click()
    wait()
    assert center.tabs.currentWidget() is view
    assert "Inherited" in view.description.toPlainText()
    assert "2. Parent" in view.origins.toPlainText()
    center.references.move(1)
    assert view.overlay is None
    assert "Inherited" not in view.description.toPlainText()
    center.close()
    parent.close()
