"""Single-file, explicitly authorized Windows repairs with recoverable byte backups."""
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from uuid import uuid4

from .project import root_origin
from .project_paths import STATE, checked, pinned, project_root, read_source, windows_handle
from .repair_rules import TRANSFORMS


def digest(data):
    return sha256(data).hexdigest()


def authorize(project, approved):
    if approved is not True:
        raise PermissionError("Explicit approval is required.")
    root = project_root(project.root)
    if root_origin(root) != "selected project" or not checked(root, "descriptor.mod").is_file():
        raise ValueError("Repairs require a selected local mod with a root descriptor.mod.")
    return root


@contextmanager
def store(project):
    # Pin the selected hierarchy before creating any project metadata.
    root = project.root
    with pinned(root):
        stat = root.stat()
        if (stat.st_dev, stat.st_ino) != project.identity:
            raise ValueError("Selected project directory has changed. Rescan before writing.")
        folder = checked(root, STATE, internal=True)
        folder.mkdir(exist_ok=True)
        with windows_handle(folder):
            lock = checked(root, f"{STATE}/operation.lock", internal=True)
            with windows_handle(lock, lock=True):
                yield folder


def write_new(path, data):
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def replace(path, data, verify=None):
    stage = path.with_name(f".rotworks-{uuid4().hex}.tmp")
    stream = stage.open("xb")
    try:
        with stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if verify:
            verify()
        os.replace(stage, path)
    finally:
        stage.unlink(missing_ok=True)


def validate_target(root, name, expected):
    path = checked(root, name)
    with windows_handle(path):
        if path.stat().st_nlink != 1:
            raise ValueError("A hard-linked repair target is not supported.")
        if digest(read_source(root, name)) != expected:
            raise ValueError("Stale file: its SHA-256 differs from the reviewed bytes.")
    return path


def verify_plan(project, proposal):
    finding = proposal.finding
    if (proposal.root != str(project.root) or proposal.classification != "Deterministic"
            or finding not in project.findings or finding.file not in project.files
            or finding.code not in TRANSFORMS):
        raise ValueError("Proposal is not authorized for this project.")
    if TRANSFORMS[finding.code](finding.file, proposal.before) != proposal.after:
        raise ValueError("Replacement differs from the verified repair rule.")


def save_record(folder, record):
    replace(folder / "record.json", json.dumps(record, indent=2).encode("utf-8"))


def apply(project, proposal, *, approved=False):
    root = authorize(project, approved)
    verify_plan(project, proposal)
    finding = proposal.finding
    target = checked(root, finding.file)
    before_hash = proposal.fingerprint
    after_hash = digest(proposal.after)
    with store(project) as state, pinned(target.parent):
        validate_target(root, finding.file, before_hash)
        tx = uuid4().hex
        folder = state / tx
        folder.mkdir()
        with windows_handle(folder):
            write_new(folder / "original.bin", proposal.before)
            if digest((folder / "original.bin").read_bytes()) != before_hash:
                raise OSError("Backup verification failed.")
            record = {"id": tx, "time": datetime.now(timezone.utc).isoformat(), "file": finding.file,
                      "rule": finding.code, "before": before_hash, "after": after_hash, "status": "prepared"}
            save_record(folder, record)
            replace(target, proposal.after, lambda: validate_target(root, finding.file, before_hash))
            validate_target(root, finding.file, after_hash)
            record["status"] = "applied"
            save_record(folder, record)
            return record


def load_record(root, tx):
    if not re.fullmatch("[0-9a-f]{32}", tx):
        raise ValueError("Invalid transaction ID.")
    path = checked(root, f"{STATE}/{tx}/record.json", internal=True)
    record = json.loads(path.read_bytes())
    if (not isinstance(record, dict) or record.get("id") != tx or not isinstance(record.get("rule"), str)
            or record["rule"] not in TRANSFORMS
            or record.get("status") not in ("prepared", "applied", "rolled back")
            or not all(isinstance(record.get(key), str) for key in ("file", "time", "before", "after"))):
        raise ValueError("Invalid repair history.")
    return record


def history(project):
    state = checked(project.root, STATE, internal=True)
    if not state.exists():
        return []
    records = [load_record(project.root, path.name) for path in state.iterdir()
               if re.fullmatch("[0-9a-f]{32}", path.name) and (path / "record.json").exists()]
    return sorted(records, key=lambda record: record["time"], reverse=True)


def rollback(project, reviewed, *, approved=False):
    root = authorize(project, approved)
    with store(project):
        tx = reviewed["id"]
        record = load_record(root, tx)
        if record != reviewed:
            raise ValueError("Transaction changed since review. Refresh history.")
        if record["status"] == "rolled back":
            raise ValueError("Already rolled back.")
        name = record["file"]
        if name not in project.files:
            raise ValueError("History target is outside the project index.")
        target = checked(root, name)
        folder = checked(root, f"{STATE}/{tx}", internal=True)
        with windows_handle(folder), pinned(target.parent):
            backup = checked(root, f"{STATE}/{tx}/original.bin", internal=True).read_bytes()
            if digest(backup) != record["before"] or digest(TRANSFORMS[record["rule"]](name, backup)) != record["after"]:
                raise ValueError("Backup or repair history failed verification.")
            current = digest(read_source(root, name))
            if current != record["before"]:
                replace(target, backup, lambda: validate_target(root, name, record["after"]))
            validate_target(root, name, record["before"])
            record["status"] = "rolled back"
            save_record(folder, record)
            return record


def export_patch(project, proposal, *, approved=False):
    root = authorize(project, approved)
    verify_plan(project, proposal)
    with store(project) as state:
        validate_target(root, proposal.finding.file, proposal.fingerprint)
        path = state / f"{uuid4().hex}.patch"
        write_new(path, proposal.patch().encode("utf-8"))
        return path
