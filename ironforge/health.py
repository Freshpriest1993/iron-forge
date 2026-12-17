"""Project health is a read-only view of the current project scan."""
from collections import Counter
from dataclasses import dataclass
from .repair_rules import TRANSFORMS


@dataclass(frozen=True)
class Item:
    title: str
    detail: str
    row: int = -1
    symbol: tuple = ()


def summarize(project):
    groups = {k: [] for k in ("Not found locally", "Duplicate entries", "Encoding",
                              "Repair candidates", "Syntax", "Coverage")}
    local = project.origin == "selected project" and "descriptor.mod" in project.descriptors
    for row, finding in enumerate(project.findings):
        family = finding.code.partition(".")[0]
        key = {"duplicate": "Duplicate entries", "encoding": "Encoding",
               "syntax": "Syntax", "scan": "Coverage"}.get(family)
        if not key:
            continue
        location = finding.file or "(directory)"
        if finding.line:
            location += f":{finding.line}"
        item = Item(f"{finding.code}   /   {location}", finding.evidence, row)
        groups[key].append(item)
        if local and finding.code in TRANSFORMS:
            groups["Repair candidates"].append(item)
    defined = set()
    refs = Counter()
    first = {}
    for h in project.symbols:
        key = (h.kind, h.value)
        if h.role == "definition":
            defined.add(key)
        elif h.role == "reference":
            refs[key] += 1
            first.setdefault(key, h)
        else:
            groups["Coverage"].append(Item(f"Unresolved {h.kind}   /   {h.file}:{h.line}", h.context))
    for key in sorted(refs.keys() - defined):
        h = first[key]
        groups["Not found locally"].append(Item(
            f"{h.kind}   /   {h.value}   /   {refs[key]} use(s)",
            f"First use in {h.file}:{h.line}\n{h.context}", symbol=key))
    return groups
