"""Explicit local workspace files. Only configuration survives a fresh scan."""
from dataclasses import dataclass, asdict
import json
import os
from pathlib import Path
from uuid import uuid4

from .project_paths import project_root, reparse
from .references import Source

SUFFIX = ".rotworks-workspace"
LIMIT = 1024 * 1024
PAGES = ("Project files", "Findings and repairs", "History", "References", "Project health", "Focus tree")


def _text(value):
    if not isinstance(value, str) or any(ord(c) < 32 for c in value):
        raise ValueError("Invalid workspace text.")
    value.encode("utf-8")
    return value


def _folder(value):
    path = Path(_text(value))
    if not path.is_absolute() or path.drive.startswith("\\\\") or ".." in path.parts:
        raise ValueError("Workspace folders must be absolute local paths.")
    return path


@dataclass(frozen=True)
class Workspace:
    project: Path
    sources: tuple
    language: str = "english"
    focus_file: str = ""
    focus_id: str = ""
    zoom: float = .8
    page: str = "Project health"
    assets: bool = False
    origins: bool = False
    version: int = 1

    @classmethod
    def parse(cls, raw):
        if len(raw) > LIMIT:
            raise ValueError("Workspace exceeds 1 MiB.")
        try:
            data = json.loads(raw.decode("utf-8-sig"))
        except RecursionError as exc:
            raise ValueError("Workspace structure is too deep.") from exc
        if (not isinstance(data, dict) or set(data) != set(cls.__dataclass_fields__)
                or type(data["version"]) is not int or data["version"] != 1):
            raise ValueError("Invalid or unsupported ROTWORKS workspace.")
        if (not isinstance(data["sources"], list) or data["page"] not in PAGES
                or type(data["assets"]) is not bool or type(data["origins"]) is not bool
                or type(data["zoom"]) not in (float, int) or not .0049 <= data["zoom"] <= 3.001):
            raise ValueError("Invalid workspace settings.")
        data["project"] = _folder(data["project"])
        for key in ("language", "focus_file", "focus_id"):
            _text(data[key])
        sources = []
        for item in data["sources"]:
            if not isinstance(item, dict) or set(item) != {"label", "root"}:
                raise ValueError("Invalid workspace source.")
            folder = None if item["root"] is None else _folder(item["root"])
            sources.append(Source(_text(item["label"]), folder))
        data["sources"] = tuple(sources)
        return cls(**data)

    @classmethod
    def read(cls, path):
        if path.suffix.casefold() != SUFFIX or reparse(path):
            raise ValueError("Select a regular ROTWORKS workspace file.")
        with path.open("rb") as file:
            result = cls.parse(file.read(LIMIT + 1))
        project_root(result.project)
        return result

    def save(self, path):
        if path.suffix.casefold() != SUFFIX:
            raise ValueError("Choose a .rotworks-workspace filename.")
        project_root(path.parent)
        if os.path.lexists(path) and (reparse(path) or not path.is_file()):
            raise ValueError("Choose a regular workspace file.")
        raw = json.dumps(asdict(self), default=str, indent=2, ensure_ascii=False).encode("utf-8")
        self.parse(raw)
        temp = path.with_name(f".workspace-{uuid4().hex}.tmp")
        with temp.open("xb") as file:
            try:
                file.write(raw)
                file.flush()
                os.fsync(file.fileno())
            except OSError:
                file.close()
                temp.unlink(missing_ok=True)
                raise
        try:
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def capture(center):
    view = center.focus_map
    selected = view.scene.selectedItems()
    return Workspace(center.project.root, tuple(center.references.sources),
                     view.language.currentData() or "", view.files.currentData() or "",
                     selected[0].node.name if selected else "",
                     max(.005, min(3., view.canvas.transform().m11())),
                     center.tabs.tabText(center.tabs.currentIndex()),
                     view.overlay is not None, view.details_tabs.currentIndex() == 1)


def restore_view(center, state):
    view = center.focus_map
    notes = []
    for combo, key, label in ((view.language, state.language, "language"),
                              (view.files, state.focus_file, "focus file")):
        index = combo.findData(key)
        if index >= 0:
            combo.setCurrentIndex(index)
        elif key:
            notes.append(f"Unavailable {label}: {key}")
    if state.focus_id and state.focus_file == view.files.currentData():
        selected = next((i for i, node in enumerate(view.nodes) if node.name == state.focus_id), None)
        if selected is not None:
            view.select(selected)
        else:
            notes.append(f"Focus no longer present: {state.focus_id}")
    view.canvas.resetTransform()
    view.canvas.scale(state.zoom, state.zoom)
    view.details_tabs.setCurrentIndex(int(state.origins and view.overlay is not None))
    for i in range(center.tabs.count()):
        if center.tabs.tabText(i) == state.page:
            center.tabs.setCurrentIndex(i)
            break
    for source in state.sources:
        if source.root is None:
            notes.append(f"Unmapped: {source.label}")
        else:
            try:
                project_root(source.root)
            except (OSError, ValueError):
                notes.append(f"Source unavailable: {source.label}")
    if notes:
        center.references.coverage.appendPlainText("\n".join(notes))
        center.status.setText(f"{center.status.text()}  /  {notes[0]} (see Coverage)")
