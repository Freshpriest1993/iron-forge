"""Ordered, read-only evidence from explicitly selected source roots."""
from collections import defaultdict
from dataclasses import dataclass, field
import json
from pathlib import Path

from .dependencies import analyze
from .project import Project, scan_project


@dataclass(frozen=True)
class Source:
    label: str
    root: Path | None = None


def snapshot_sources(path):
    """Preserve enabled_mods array membership and order. Descriptor strings are labels only."""
    with Path(path).open("rb") as stream:
        raw = stream.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        raise ValueError("Snapshot exceeds the 1 MiB inspection limit.")
    payload = json.loads(raw.decode("utf-8-sig"))
    entries = payload.get("enabled_mods") if isinstance(payload, dict) else None
    if not isinstance(entries, list) or not all(isinstance(x, str) and x.strip() for x in entries):
        raise ValueError("Expected an enabled_mods array of descriptor names.")
    return [Source(label) for label in entries]


@dataclass
class ReferenceIndex:
    # Positions are one-based throughout, including unavailable and unmapped slots.
    status: list[str] = field(default_factory=list)
    entries: dict = field(default_factory=lambda: defaultdict(list))
    duplicates: set = field(default_factory=set)
    notes: list[str] = field(default_factory=list)
    shared_paths: dict = field(default_factory=dict)
    projects: dict = field(default_factory=dict)
    scan_count: int = 0
    links: list = field(default_factory=list)

    def matches(self, kind, value):
        return self.entries.get((kind, value), [])

    def describe(self, kind, value):
        rows = self.matches(kind, value)
        definitions = sum(hit.role == "definition" for _, hit in rows)
        description = f"{definitions} definitions · {len(rows)-definitions} references"
        if not definitions:
            description += " · target not found in indexed sources"
        return description


@dataclass
class IndexSession:
    """One ordered snapshot per dashboard. A project scan can seed the next snapshot."""
    sources: tuple = ()
    index: ReferenceIndex | None = None
    project: Project | None = None
    scans: int = 0

    def invalidate(self):
        self.index = self.project = None
        self.sources = ()


def build_index(sources, progress=None, keep_projects=True, seed=None):
    index = ReferenceIndex()
    seen_roots = {}
    paths = defaultdict(list)
    for position, source in enumerate(sources, 1):
        label = f"{position}. {source.label}"
        if progress:
            progress(f"Indexing {label} ({position}/{len(sources)})")
        if source.root is None:
            index.status.append("unmapped")
            index.notes.append(f"{label} — unmapped descriptor. Select its source folder to include it.")
            continue
        try:
            if seed is not None and seed.root == source.root:
                project = seed
            else:
                index.scan_count += 1
                project = scan_project(source.root)
        except (OSError, ValueError) as exc:
            index.status.append("unavailable")
            index.notes.append(f"{label} — unavailable: {exc}")
            continue
        if project.identity in seen_roots:
            index.status.append(f"already indexed at position {seen_roots[project.identity]}")
            index.notes.append(f"{label} — same physical folder as position {seen_roots[project.identity]}.")
            continue
        seen_roots[project.identity] = position
        if keep_projects:
            index.projects[position] = project
        identity = project.descriptors.get("descriptor.mod", {}).get("name", source.root.name)
        problems = [f for f in project.findings if f.code.startswith(("scan.", "syntax."))]
        state = "partial" if problems else "available"
        origin = project.origin
        if origin == "selected project":
            origin = "local mod folder" if "descriptor.mod" in project.descriptors else "local folder"
        index.status.append(f"{state} · {origin} · {identity}")
        for f in problems:
            index.notes.append(f"{label} · {f.file or '(directory)'}:{f.line or '—'} · {f.evidence}")
        for name in sorted(project.files):
            paths[name.casefold()].append((position, name))
        for hit in project.symbols:
            if hit.role == "unresolved":
                index.notes.append(f"{label} · {hit.file}:{hit.line} · unresolved {hit.kind} "
                                   f"({hit.form}): {hit.value}\n{hit.excerpt}")
            else:
                index.entries[hit.kind, hit.value].append((position, hit))
    index.duplicates = {key for key, rows in index.entries.items()
                        if sum(h.role == "definition" for _, h in rows) > 1}
    index.shared_paths = {name: rows for name, rows in paths.items() if len({p for p, _ in rows}) > 1}
    index.links = analyze(index)
    return index
