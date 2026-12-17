"""Local, literal focus strings and sprite textures. Never follow paths outside the index."""
from dataclasses import dataclass, field
from io import BytesIO
import re

from .project_paths import checked, read_source, source_text

HEADER = re.compile(r'^\s*l_([a-z_]+)\s*:\s*(?:#.*)?$', re.I)
ENTRY = re.compile(r'^\s*([\w.-]+)\s*:\s*\d*\s*"((?:[^"\\]|\\.)*)"\s*(?:#.*)?$')
ESCAPE = re.compile(r'\\([n"\\])')
LIMIT = 8 * 1024 * 1024


def unique(mapping, key, value):
    if key in mapping and mapping[key] != value:
        mapping[key] = None
    else:
        mapping[key] = value


def strings(data, wanted, languages):
    lang = None
    for line in data.decode("utf-8-sig").lstrip("\ufeff").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if lang is None:
            match = HEADER.fullmatch(line)
            if not match:
                return
            lang = match[1].lower()
            continue
        if line.partition(":")[0].strip() not in wanted:
            continue
        match = ENTRY.fullmatch(line)
        if match:
            value = ESCAPE.sub(lambda m: "\n" if m[1] == "n" else m[1], match[2])
            unique(languages.setdefault(lang, {}), match[1], value)


def sprites(text, wanted, result):
    from .project import TOKEN
    stack = []
    older = previous = ""
    for match in TOKEN.finditer(text):
        token = match[0]
        if token.startswith("#"):
            continue
        if token == "{":
            stack.append({} if previous == "=" and older.lower() == "spritetype" else None)
        elif token == "}" and stack:
            entry = stack.pop()
            if entry and entry.get("name") in wanted and entry.get("texturefile"):
                unique(result, entry["name"], entry["texturefile"].replace("\\", "/").casefold())
        elif stack and stack[-1] is not None and previous == "=":
            stack[-1][older.lower()] = token.strip('"')
        older, previous = previous, token


@dataclass
class Assets:
    languages: dict = field(default_factory=dict)
    sprites: dict = field(default_factory=dict)
    textures: dict = field(default_factory=dict)

    def label(self, node, language):
        key = node.attrs.get("text", node.name)
        entries = self.languages.get(language, {})
        title = entries.get(key) or node.name
        desc = entries.get(node.attrs.get("desc", key + "_desc")) or ""
        return title, desc

    def texture(self, node):
        return self.textures.get(self.sprites.get(node.attrs.get("icon")))


def collect(project, notes=None):
    assets = Assets()
    if not project.focuses:
        return assets
    wanted = set()
    icons = set()
    for node in project.focuses:
        key = node.attrs.get("text", node.name)
        wanted.update((key, node.attrs.get("desc", key + "_desc")))
        icons.add(node.attrs.get("icon"))
    for path in sorted(project.files):
        lower = path.casefold()
        try:
            if lower.startswith("localisation/") and lower.endswith(".yml"):
                strings(read_source(project.root, path), wanted, assets.languages)
            elif lower.startswith("interface/") and lower.endswith(".gfx"):
                sprites(source_text(read_source(project.root, path)), icons, assets.sprites)
            elif lower.startswith("gfx/") and lower.endswith((".dds", ".png", ".tga")):
                assets.textures[lower] = path
        except (ValueError, OSError) as exc:
            if notes is not None:
                notes.append(f"{project.root / path}: {exc}")
            continue
    return assets


def thumbnail(project, path):
    """Decode only indexed texture files and bound source size and dimensions."""
    if not path or path not in project.files or not path.lower().startswith("gfx/"):
        return None
    try:
        from PIL import Image
    except ImportError:
        return None
    try:
        with checked(project.root, path).open("rb") as stream:
            raw = stream.read(LIMIT + 1)
        if len(raw) > LIMIT:
            return None
        with Image.open(BytesIO(raw), formats=["DDS", "PNG", "TGA"]) as image:
            if max(image.size) > 2048:
                return None
            image.thumbnail((96, 96))
            return image.convert("RGBA")
    except Exception:  # A malformed optional texture must not prevent opening the project.
        return None
