"""Keep generated test files in the workspace on Windows and other platforms."""

from pathlib import Path
import shutil
from uuid import uuid4

import pytest


@pytest.fixture
def case_dir():
    # Python 3.14 gives mode 0700 special Windows ACLs. Use inherited permissions.
    path = Path(__file__).resolve().parents[1] / ".work" / f"case-{uuid4().hex}"
    path.mkdir(parents=True)
    try:
        yield path
    finally:
        shutil.rmtree(path)
