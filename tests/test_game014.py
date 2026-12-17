import pytest
from ironforge.focus_assets import thumbnail, strings
from ironforge.project import scan_project


@pytest.fixture
def demo(case_dir):
    for name, body in {
        "common/national_focus/sample.txt": """focus_tree = {
          focus = { id = A icon = GFX_a x = 0 y = 0 }
          focus = { id = B icon = { GFX_other = { check = yes } GFX_a = yes } x = 2 y = 0 }
          focus = { id = C icon = GFX_bad x = 3 y = 0 }
        }""",
        "interface/icons.gfx": r'''spriteTypes = {
            SpriteType = { name = "GFX_a" textureFile = "gfx\goals\demo.dds" }
            spriteType = { name = "GFX_bad" texturefile = "../outside.dds" }
        }''',
        "localisation/english/test_l_english.yml": r'''l_english:
 A:0 "Lower Taxes"
 A_desc: "A \"quote\"\nAnd another line"
 B: "Another"
''',
        "localisation/french/test_l_french.yml": 'l_french:\n A: "Réforme"\n'
    }.items():
        path = case_dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8-sig")
    path = case_dir / "gfx/goals/demo.dds"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"bad texture")
    return case_dir


def test_names_and_descriptions(demo):
    p = scan_project(demo)
    a, b, c = p.focuses
    assert p.assets.label(a, "english") == ("Lower Taxes", 'A "quote"\nAnd another line')
    assert p.assets.label(a, "french") == ("Réforme", "")
    assert p.assets.label(b, "french") == ("B", "")
    assert p.assets.label(c, "english") == ("C", "")


def test_conflicting_translations():
    languages = {}
    strings(b'l_english:\n A: "One"\n A: "Two"\n # A: "False"\n X: "Other"', {"A"}, languages)
    assert languages == {"english": {"A": None}}


def test_dynamic_and_invalid(demo):
    p = scan_project(demo)
    a, b, c = p.focuses
    assert b.attrs["fallback_icon"] == "GFX_a"
    assert p.assets.texture(b) == p.assets.texture(a) == "gfx/goals/demo.dds"
    assert p.assets.texture(c) is None
    assert thumbnail(p, p.assets.texture(a)) is None
    assert thumbnail(p, "../outside.dds") is None


@pytest.mark.parametrize("ext", ["dds", "png", "tga"])
def test_decoding(demo, ext):
    image = pytest.importorskip("PIL.Image")
    path = demo / f"gfx/goals/picture.{ext}"
    image.new("RGBA", (180, 90), "blue").save(path)
    p = scan_project(demo)
    assert thumbnail(p, path.relative_to(demo).as_posix()).size == (96, 48)


def test_language_and_title_search(demo):
    image = pytest.importorskip("PIL.Image")
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    from ironforge.focus_view import FocusView
    image.new("RGBA", (40, 40), "green").save(demo / "gfx/goals/demo.dds")
    app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
    view = FocusView()
    view.load(scan_project(demo))
    assert view.cards[0].icon and view.cards[1].icon and not view.cards[2].icon
    view.select(1)
    assert "script fallback" in view.description.toPlainText()
    view.query.setText("taxes")
    view.find(False)
    assert view.source.toPlainText().startswith("A ")
    view.language.setCurrentIndex(view.language.findData("french"))
    assert view.description.toPlainText().startswith("Réforme")
    view.language.setCurrentIndex(view.language.findData(""))
    assert view.cards[0].title == "A"
    view.load(None)
    assert not view.description.toPlainText()
    assert not (demo / ".rotworks").exists()
    view.close()
