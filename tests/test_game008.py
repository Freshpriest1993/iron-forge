"""GAME-008: repairing one localisation file must leave its sibling intact."""
from codecs import BOM_UTF8

from ironforge.project import scan_project
from ironforge.repair_rules import BOM_RULE, propose
from ironforge.transactions import apply, rollback


def test_two_file_repair_and_reverse_rollback(case_dir):
    (case_dir / "descriptor.mod").write_text('name="GAME-008"\n', encoding="utf-8")
    clean = {}
    for key, label in (("FE_SINGLE_PLAYER", "Alpha"), ("FE_EXIT", "Bravo")):
        path = f"localisation/english/replace/{label}_l_english.yml"
        clean[path] = BOM_UTF8 + f'l_english:\r\n {key}:0 "ROTWORKS {label}"\r\n'.encode()
        (case_dir / path).parent.mkdir(parents=True, exist_ok=True)
        (case_dir / path).write_bytes(BOM_UTF8 + clean[path])

    def verify(*broken):
        project = scan_project(case_dir)
        findings = [f for f in project.findings if f.code == BOM_RULE]
        assert sorted(f.file for f in findings) == sorted(broken)
        for path, data in clean.items():
            prefix = BOM_UTF8 if path in broken else b""
            assert (case_dir / path).read_bytes() == prefix + data
        return project, {f.file: f for f in findings}

    a, b = clean
    project, issues = verify(a, b)
    second = apply(project, propose(project, issues[b]), approved=True)
    project, issues = verify(a)
    first = apply(project, propose(project, issues[a]), approved=True)
    project, _ = verify()
    rollback(project, first, approved=True)
    project, _ = verify(a)
    rollback(project, second, approved=True)
    verify(a, b)
