"""Ordered, read-only fallback assets for one project's focus definitions."""
from dataclasses import dataclass, field
from pathlib import Path

from .focus_assets import Assets, collect
from .project_paths import SKIP, project_root, reparse


@dataclass
class Layer:
    root: Path
    focuses: list
    files: set = field(default_factory=set)


@dataclass
class Overlay(Assets):
    owners: dict = field(default_factory=dict)
    notes: list = field(default_factory=list)
    sources: list = field(default_factory=list)

    def merge(self, assets, source, label):
        self.sources.append((label, source))
        for language, entries in assets.languages.items():
            self._add(self.languages.setdefault(language, {}), entries, ("text", language))
        self._add(self.sprites, assets.sprites, ("sprite",))
        self._add(self.textures, assets.textures, ("texture",))

    def _add(self, mapping, entries, prefix):
        for key, value in entries.items():
            # An ambiguous local declaration must not silently inherit a lower layer.
            if key not in mapping:
                mapping[key] = value
                self.owners[prefix + (key,)] = len(self.sources) - 1

    def texture_source(self, node):
        key = self.sprites.get(node.attrs.get("icon"))
        pos = self.owners.get(("texture", key), 0)
        return self.sources[pos][1]

    def provenance(self, node, language):
        key = node.attrs.get("text", node.name)
        desc = node.attrs.get("desc", key + "_desc")
        icon = node.attrs.get("icon")
        texture = self.sprites.get(icon)
        rows = []
        for name, lookup, value in (
            ("Name", ("text", language, key), self.languages.get(language, {}).get(key)),
            ("Description", ("text", language, desc), self.languages.get(language, {}).get(desc)),
            ("Sprite", ("sprite", icon), texture),
            ("Texture", ("texture", texture), self.textures.get(texture)),
        ):
            pos = self.owners.get(lookup)
            if pos is None:
                origin = "Unavailable"
            else:
                origin = self.sources[pos][0]
                if value is None:
                    origin += " (conflicting definitions)"
            rows.append(f"{name}  /  {origin}")
        if texture:
            rows.append(texture)
        return "\n".join(rows)


def asset_files(layer, notes):
    for folder, suffixes in (("interface", (".gfx",)), ("localisation", (".yml",)),
                             ("gfx", (".dds", ".png", ".tga"))):
        pending = [layer.root / folder]
        while pending:
            directory = pending.pop()
            try:
                if not directory.is_dir():
                    continue
                project_root(directory)
                for path in directory.iterdir():
                    if path.name.startswith(".") or path.name.casefold() in SKIP:
                        continue
                    if reparse(path):
                        notes.append(f"Skipped linked path: {path}")
                    elif path.is_dir():
                        pending.append(path)
                    elif path.suffix.lower() in suffixes and path.is_file():
                        layer.files.add(path.relative_to(layer.root).as_posix())
            except (OSError, ValueError) as exc:
                notes.append(str(exc))


def inherit(project, sources):
    overlay = Overlay()
    overlay.merge(project.assets, project, "Selected project")
    seen = {project.identity}
    for position, source in enumerate(sources, 1):
        label = f"{position}. {source.label}"
        if source.root is None:
            overlay.notes.append(f"{label} is unmapped")
            continue
        try:
            root = project_root(source.root)
            stat = root.stat()
            identity = stat.st_dev, stat.st_ino
            if identity in seen:
                continue
            seen.add(identity)
            layer = Layer(root, project.focuses)
            asset_files(layer, overlay.notes)
            overlay.merge(collect(layer, overlay.notes), layer, label)
        except (OSError, ValueError) as exc:
            overlay.notes.append(f"{label}: {exc}")
    return overlay
