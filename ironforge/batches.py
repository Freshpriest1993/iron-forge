"""Recoverable duplicate-BOM batches sharing the single-file writer lock."""
from datetime import datetime, timezone
import json
import re
from uuid import uuid4

from . import transactions as tx
from .project_paths import STATE, MAX_SOURCE, checked, pinned, read_source, windows_handle
from .repair_rules import BOM_RULE, remove_double_bom


def _unique(names):
    keys = [name.casefold() for name in names]
    if not keys or len(set(keys)) != len(keys):
        raise ValueError("Select distinct files for a batch.")


def _load(project, key):
    if not isinstance(key, str) or not re.fullmatch(r"batch-[0-9a-f]{32}", key):
        raise ValueError("Invalid batch ID.")
    path = checked(project.root, f"{STATE}/{key}/record.json", internal=True)
    record = json.loads(path.read_bytes())
    if (not isinstance(record, dict) or record.get("id") != key
            or record.get("identity") != list(project.identity)
            or record.get("rule") != BOM_RULE
            or not isinstance(record.get("time"), str)
            or record.get("status") not in ("prepared", "applied", "recovering", "rolled back", "recovered")
            or not isinstance(record.get("files"), list)):
        raise ValueError("Invalid or foreign batch history.")
    for entry in record["files"]:
        if (not isinstance(entry, dict) or not isinstance(entry.get("file"), str)
                or not all(isinstance(entry.get(k), str) and re.fullmatch("[a-f0-9]{64}", entry[k])
                           for k in ("before", "after"))):
            raise ValueError("Invalid batch member.")
    _unique(e["file"] for e in record["files"])
    return record


def batch_history(project):
    state = checked(project.root, STATE, internal=True)
    if not state.exists():
        return []
    records = [_load(project, d.name) for d in state.iterdir()
               if re.fullmatch("batch-[0-9a-f]{32}", d.name)
               and checked(project.root, f"{STATE}/{d.name}/record.json", internal=True).exists()]
    return sorted(records, key=lambda r: r["time"], reverse=True)


def _backup(folder, index, entry):
    path = checked(folder, f"{index}.bin")
    with path.open("rb") as stream:
        data = stream.read(MAX_SOURCE + 1)
    if (len(data) > MAX_SOURCE or tx.digest(data) != entry["before"]
            or tx.digest(remove_double_bom(entry["file"], data)) != entry["after"]):
        raise ValueError("Batch backup failed verification.")
    return data


def _write(root, entry, data, source, destination):
    name = entry["file"]
    path = checked(root, name)
    with pinned(path.parent):
        tx.replace(path, data, lambda: tx.validate_target(root, name, entry[source]))
        tx.validate_target(root, name, entry[destination])


def _restore(root, folder, record, indices, result):
    errors = []
    for i in reversed(indices):
        e = record["files"][i]
        try:
            data = _backup(folder, i, e)
            if tx.digest(read_source(root, e["file"])) != e["before"]:
                _write(root, e, data, "after", "before")
            else:
                tx.validate_target(root, e["file"], e["before"])
        except (ValueError, OSError) as exc:
            errors.append(f"{e['file']} - {exc}")
    if errors:
        raise OSError("Recovery incomplete. Review History. " + " | ".join(errors))
    record["status"] = result
    tx.save_record(folder, record)
    return record


def apply_batch(project, plans, *, approved=False):
    root = tx.authorize(project, approved)
    plans = tuple(plans)
    _unique(p.finding.file for p in plans)
    for p in plans:
        tx.verify_plan(project, p)
        if p.finding.code != BOM_RULE:
            raise ValueError("Only duplicate UTF-8 BOM repairs are supported.")
    with tx.store(project) as state:
        for p in plans:
            tx.validate_target(root, p.finding.file, p.fingerprint)
        folder = state / ("batch-" + uuid4().hex)
        folder.mkdir()
        with windows_handle(folder):
            record = dict(id=folder.name, identity=list(project.identity), rule=BOM_RULE,
                          time=datetime.now(timezone.utc).isoformat(), status="prepared", files=[])
            for i, p in enumerate(plans):
                entry = dict(file=p.finding.file, before=p.fingerprint, after=tx.digest(p.after))
                tx.write_new(folder / f"{i}.bin", p.before)
                _backup(folder, i, entry)
                record["files"].append(entry)
            tx.save_record(folder, record)
            attempted = []
            try:
                for i, p in enumerate(plans):
                    attempted.append(i)
                    _write(root, record["files"][i], p.after, "before", "after")
                record["status"] = "applied"
                tx.save_record(folder, record)
                return record
            except Exception as exc:
                _restore(root, folder, record, attempted, "recovered")
                raise OSError(f"Batch stopped. Original bytes restored. {exc}") from exc


def rollback_batch(project, reviewed, *, approved=False):
    root = tx.authorize(project, approved)
    with tx.store(project):
        record = _load(project, reviewed["id"])
        if reviewed != record or record["status"] in ("rolled back", "recovered"):
            raise ValueError("Batch changed or already restored. Refresh history.")
        folder = checked(root, f"{STATE}/{record['id']}", internal=True)
        with windows_handle(folder):
            for i, e in enumerate(record["files"]):
                if e["file"] not in project.files:
                    raise ValueError("Batch target missing from index.")
                _backup(folder, i, e)
                current = tx.digest(read_source(root, e["file"]))
                if current not in (e["before"], e["after"]):
                    raise ValueError(f"Later edit in {e['file']}. Rollback stopped.")
                tx.validate_target(root, e["file"], current)
            record["status"] = "recovering"
            tx.save_record(folder, record)
            return _restore(root, folder, record, range(len(record["files"])), "rolled back")
