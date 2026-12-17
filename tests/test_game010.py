from codecs import BOM_UTF8 as BOM
import pytest

from ironforge.localisation import inspect, MISSING, EXCESS, HEADER, DUPLICATE, COLON
from ironforge.project import scan_project
from ironforge.repair_rules import propose, TRANSFORMS
from ironforge.transactions import apply, rollback
from ironforge.batches import apply_batch

NAME = "localisation/english/test_l_english.yml"
BODY = 'l_english:\r\n TEST:0 "台灣"\n FINAL: "End"'.encode()


@pytest.mark.parametrize("n,code", [(0, MISSING), (3, EXCESS), (9, EXCESS)])
def test_signature_roundtrip(case_dir, n, code):
    path = case_dir / NAME
    path.parent.mkdir(parents=True)
    (case_dir / "descriptor.mod").write_text('name="Test"')
    original = BOM * n + BODY
    path.write_bytes(original)
    project = scan_project(case_dir)
    finding, = project.findings
    assert finding.code == code
    plan = propose(project, finding)
    assert plan.after == BOM + BODY
    with pytest.raises(ValueError):
        apply_batch(project, [plan], approved=True)
    record = apply(project, plan, approved=True)
    assert path.read_bytes() == BOM + BODY
    clean = scan_project(case_dir)
    assert not clean.findings
    rollback(clean, record, approved=True)
    assert path.read_bytes() == original


@pytest.mark.parametrize("body", [BODY + b"\xff", BODY + b"\x00", b"l_french:\n", b"l_english\n", b""])
def test_no_inferred_repairs(body):
    items = list(inspect(NAME, body))
    assert items and all(f.code not in TRANSFORMS for f in items)


def test_line_evidence():
    data = BOM + b'l_english:\r\n KEY:0 "one"\n # KEY:0 "ignored"\r KEY:1 "two"\n OTHER 0 "bad"'
    assert [(f.code, f.line) for f in inspect(NAME, data)] == [(DUPLICATE, 4), (COLON, 5)]
    assert next(inspect(NAME, BOM + b"l_french:")).code == HEADER
    assert not list(inspect("other/test_l_english.yml", BODY))
    assert not list(inspect(NAME, BOM + BODY))
