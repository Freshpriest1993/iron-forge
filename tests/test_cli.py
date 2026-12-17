import json
import os
from pathlib import Path
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "normal.txt"


def run_cli(*args):
    return subprocess.run(
        [sys.executable, "-B", "-m", "ironforge", *map(str, args)], cwd=ROOT,
        capture_output=True, encoding="utf-8",
        check=False,
    )


def test_report_file_and_stdout(case_dir):
    target = case_dir / "audit.json"
    result = run_cli("audit", FIXTURE, "--format", "json", "--output", target)
    assert result.returncode == 0, result.stderr
    assert result.stdout == ""
    assert json.loads(target.read_text(encoding="utf-8"))["summary"]["records"] == 4
    plain = run_cli("audit", FIXTURE)
    assert plain.returncode == 0
    assert "2 occurrence(s)" in plain.stdout
    assert "inferred category = script" in plain.stdout


def test_existing_file_is_preserved(case_dir):
    path = case_dir / "important.txt"
    path.write_bytes(b"original evidence")
    result = run_cli("audit", path, "--output", path)
    assert result.returncode == 1
    assert path.read_bytes() == b"original evidence"


@pytest.mark.parametrize("scenario", ["missing", "bad-codec", "bad-bytes", "unknown-option"])
def test_failure_is_actionable(case_dir, scenario):
    target = case_dir / "report.txt"
    args = {
        "missing": [case_dir / "absent"],
        "bad-codec": [FIXTURE, "--encoding", "no-such-encoding"],
        "bad-bytes": [FIXTURE, "--encoding", "utf-32"],
        "unknown-option": [FIXTURE, "--bad-option"],
    }[scenario]
    result = run_cli("audit", *args, "--output", target)
    assert result.returncode == (2 if scenario == "unknown-option" else 1)
    assert result.stderr.strip() and "Traceback" not in result.stderr
    assert not target.exists()


@pytest.mark.parametrize("output_format", ["json", "text"])
@pytest.mark.parametrize("destination", ["pipe", "file"])
def test_redirected_stdout_emits_utf8(case_dir, output_format, destination):
    message = "日本語 中文 Кириллица"
    path = case_dir / "unicode.txt"
    path.write_text(f"[12:00:00][E][file.cpp:3]: {message}", encoding="utf-8")
    command = [sys.executable, "-B", "-m", "ironforge", "audit", str(path),
               "--format", output_format]
    # Simulate a legacy Windows stream even on machines whose default is UTF-8.
    env = {**os.environ, "PYTHONIOENCODING": "cp1252:strict"}
    if destination == "pipe":
        result = subprocess.run(command, cwd=ROOT, env=env, capture_output=True)
        data = result.stdout
    else:
        target = case_dir / "redirected.bin"
        with target.open("wb") as stream:
            result = subprocess.run(command, cwd=ROOT, env=env, stdout=stream,
                                    stderr=subprocess.PIPE)
        data = target.read_bytes()
    assert result.returncode == 0, result.stderr
    report = data.decode("utf-8")
    if output_format == "json":
        assert json.loads(report)["groups"][0]["message"] == message
    else:
        assert message in report
