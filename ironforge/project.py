"""Read-only HOI IV project indexing and evidence-based findings."""
from collections import defaultdict
from dataclasses import dataclass, field, replace
from pathlib import Path, PureWindowsPath
import re

from .focus_layout import Focus
from .focus_assets import Assets, collect
from .project_paths import SKIP, project_root, read_source, relative_parts, reparse, source_text
from .repair_rules import Finding
from .localisation import inspect as inspect_localisation
from .symbols import EVENTS, FOCUS_EDGES, focus_scope, assignment_form, record_symbol


@dataclass
class Project:
    root: Path
    origin: str
    identity: tuple
    files: set = field(default_factory=set)
    descriptors: dict = field(default_factory=dict)
    findings: list = field(default_factory=list)
    symbols: list = field(default_factory=list)
    focuses: list = field(default_factory=list)
    assets: Assets = field(default_factory=Assets)
    _by_path: dict = field(default_factory=lambda: defaultdict(list))
    _by_name: dict = field(default_factory=lambda: defaultdict(list))

    def index(self, name):
        self.files.add(name)
        self._by_path[name.casefold()].append(name)
        self._by_name[PureWindowsPath(name).name.casefold()].append(name)

    def resolve(self, reference):
        path = PureWindowsPath(reference)
        if path.name.lower().startswith("ugc_") and path.suffix.lower() == ".mod":
            return "Workshop descriptor", []
        if path.is_absolute():
            if not path.is_relative_to(self.root):
                outside = "/" + path.as_posix().casefold().strip("/") + "/"
                if "/steamapps/workshop/content/394360/" in outside:
                    return "external Workshop installation", []
                if "/steamapps/common/hearts of iron iv/" in outside:
                    return "external vanilla installation", []
                return "external absolute reference", []
            path = path.relative_to(self.root)
        try:
            parts = relative_parts(str(path))
        except ValueError:
            return "external or unsafe reference", []
        matches = self._by_path.get("/".join(parts).casefold(), [])
        if len(parts) == 1:
            matches = self._by_name.get(parts[0].casefold(), [])
        if len(matches) > 1:
            return "ambiguous local reference", list(matches)
        if matches:
            if len(parts) == 1 and "/" in matches[0]:
                return "basename candidate; origin unverified", list(matches)
            return f"{self.origin} candidate; load order unverified", list(matches)
        return "missing locally; vanilla or dependency possible", []


TOKEN = re.compile(r'#[^\r\n]*|"(?:\\.|[^"\\])*"|[{}=]|[^\s{}="#]+|"', re.DOTALL)


def inspect_script(name, text, symbols, descriptors, focuses=None):
    """Read assignments once, retaining scope, line evidence and structural findings."""
    scope = []
    owner_frame = None
    offsets = []
    openings = []
    # A supported event call block needs its own direct id assignment.
    pending_event_ids = {}
    lines = text.split("\n")
    lower = name.casefold()
    previous = older = ""
    line = 1
    end = 0
    for match in TOKEN.finditer(text):
        line += text.count("\n", end, match.start())
        token = match[0]
        token_line = line
        line += token.count("\n")
        end = match.end()
        if token.startswith("#"):
            continue
        if token == '"':
            yield Finding("syntax.quote", name, token_line, "Unterminated quoted string.")
            return
        if token == "{":
            key = older if previous == "=" else ""
            form = assignment_form(lower, scope, key)
            if form and key in EVENTS:
                pending_event_ids[len(scope)+1] = form
            elif form and key not in FOCUS_EDGES:
                record_symbol(symbols, form, "{…}", name, token_line, lines, unsupported=True)
            scope.append(key)
            openings.append(token_line)
            offsets.append(match.start())
            if ((lower.startswith("common/national_focus/") and focus_scope(scope))
                    or (lower.startswith("events/") and len(scope) == 1 and key in EVENTS)):
                owner_frame = len(scope), len(symbols)
                attributes = {}
        elif token == "}":
            if scope:
                pending = pending_event_ids.pop(len(scope), None)
                if pending:
                    record_symbol(symbols, pending, "(no direct id)", name, openings[-1],
                                  lines, unsupported=True)
                if owner_frame and len(scope) == owner_frame[0]:
                    # IDs can follow effects. Bind only complete, unambiguous declarations.
                    start = owner_frame[1]
                    defs = [h for h in symbols[start:] if h.role == "definition"]
                    if len(defs) == 1:
                        owner = (defs[0].kind, defs[0].value)
                        if focuses is not None and owner[0] == "focus":
                            if "icon" not in attributes and "fallback_icon" in attributes:
                                attributes["icon"] = attributes["fallback_icon"]
                            refs = tuple(h for h in symbols[start:]
                                         if h.kind == "focus" and h.form in FOCUS_EDGES)
                            focuses.append(Focus(owner[1], name, openings[-1], token_line, attributes, refs))
                        for i in range(start, len(symbols)):
                            if symbols[i].role == "reference":
                                symbols[i] = replace(symbols[i], owner=owner)
                    owner_frame = None
                offsets.pop()
                scope.pop()
                openings.pop()
            else:
                yield Finding("syntax.brace", name, token_line, "Closing brace has no matching opening brace.")
        elif previous == "=" and token != "=":
            value = token.strip('"')
            if (owner_frame and len(scope) == owner_frame[0] + 1 and scope[-1] == "icon"
                    and older.startswith("GFX_") and value == "yes"):
                attributes.setdefault("fallback_icon", older)
            if lower.endswith(".mod") and not scope:
                if older in {"name", "path", "archive", "supported_version", "remote_file_id"}:
                    descriptors[name][older] = value
            if owner_frame and len(scope) == owner_frame[0] and older in ("x", "y", "relative_position_id", "icon", "text", "desc"):
                attributes[older] = value
            form = assignment_form(lower, scope, older)
            if form:
                if older == "id":
                    pending_event_ids.pop(len(scope), None)
                record_symbol(symbols, form, value, name, token_line, lines)
                if form[2] in FOCUS_EDGES and offsets:
                    symbols[-1] = replace(symbols[-1], group=offsets[-1])
        older, previous = previous, token
    for start in openings:
        yield Finding("syntax.brace", name, start, "Opening brace has no matching closing brace.")


def root_origin(root):
    parts = [p.casefold() for p in root.parts]
    if "workshop/content/394360/" in "/".join(parts) + "/":
        return "Workshop installation"
    if (root / "hoi4.exe").exists() or "steamapps/common/hearts of iron iv/" in "/".join(parts) + "/":
        return "vanilla installation"
    return "selected project"


def scan_project(folder, audit=None):
    root = project_root(folder)
    stat = root.stat()
    result = Project(root, root_origin(root), (stat.st_dev, stat.st_ino))
    definitions = defaultdict(list)
    pending = [root]
    while pending:
        directory = pending.pop()
        try:
            project_root(directory)
            entries = sorted(directory.iterdir())
        except (ValueError, OSError) as exc:
            result.findings.append(Finding("scan.access", "", None, str(exc)))
            continue
        for path in entries:
            name = path.relative_to(root).as_posix()
            if path.name.casefold() in SKIP or path.name.startswith("."):
                continue
            try:
                if reparse(path):
                    result.findings.append(Finding("scan.link", name, None, "Linked entry excluded."))
                    continue
                if path.is_dir():
                    pending.append(path)
                    continue
                if not path.is_file():
                    continue
                result.index(name)
                suffix = path.suffix.lower()
                if suffix == ".mod":
                    result.descriptors[name] = {}
                if suffix not in {".txt", ".gui", ".gfx", ".asset", ".mod", ".yml"}:
                    continue
                data = read_source(root, name)
                if suffix == ".yml":
                    result.findings.extend(inspect_localisation(name, data))
                else:
                    text = source_text(data).replace("\r\n", "\n").replace("\r", "\n")
                    result.findings.extend(inspect_script(name, text, result.symbols, result.descriptors, result.focuses))
            except (OSError, ValueError) as exc:
                result.findings.append(Finding("scan.access", name, None, str(exc)))
    for hit in result.symbols:
        if hit.role == "definition":
            definitions[hit.kind, hit.value].append((hit.file, hit.line))
    for (kind, value), locations in definitions.items():
        if len(locations) > 1:
            evidence = ", ".join(f"{file}:{line}" for file, line in locations)
            for file, line in locations:
                result.findings.append(Finding(f"duplicate.{kind}", file, line, f"{value} declared at {evidence}", value))
    if audit:
        for i, group in enumerate(audit["groups"], 1):
            code = f"log.{i}.{group['inferred_category']}"
            if not group["content_locations"]:
                result.findings.append(Finding(code, "", None, group["message"]))
            for ref in group["content_locations"]:
                status, candidates = result.resolve(ref["file"])
                exact = len(candidates) == 1 and status.startswith(result.origin + " candidate")
                evidence = f"{ref['file']}:{ref['line']} — {status}\n{group['message']}"
                if candidates and not exact:
                    evidence += "\nLocal candidates: " + ", ".join(candidates)
                result.findings.append(Finding(code, candidates[0] if exact else "",
                                               ref["line"] if exact else None, evidence))
    result.assets = collect(result)
    return result


def source_window(project, name, line, radius=4):
    if name not in project.files:
        raise ValueError("File is outside the project index.")
    text = source_text(read_source(project.root, name)).replace("\r\n", "\n").replace("\r", "\n")
    lines = text.removesuffix("\n").split("\n") if text else []
    nearest = min(max(1, line), len(lines))
    first = max(1, nearest - radius)
    return len(lines), first, "\n".join(f"{i:>6}  {lines[i-1]}"
                                       for i in range(first, min(len(lines), nearest+radius)+1))


def inspect_lines(project, name, line=1, radius=4):
    count, _, context = source_window(project, name, line, radius)
    if not count:
        return "(empty file)"
    if not 1 <= line <= count:
        return f"Reported line {line} is outside this {count}-line file."
    return context
