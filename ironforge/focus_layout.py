"""Static focus positions and file-scoped links from the current scan."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from .dependencies import components


@dataclass
class Focus:
    name: str
    file: str
    line: int
    end: int
    attrs: dict
    refs: tuple


def layout(nodes, totals):
    by_id = defaultdict(list)
    warnings = [[] for n in nodes]
    coords, edges, graph = {}, [], defaultdict(set)
    for i, node in enumerate(nodes):
        by_id[node.name].append(i)
    for i, node in enumerate(nodes):
        if totals[node.name] > 1:
            warnings[i].append("Duplicate ID in project")
        groups = Counter(h.group for h in node.refs if h.form == "prerequisite")
        for hit in node.refs:
            key = hit.value
            if hit.role != "reference":
                warnings[i].append("Dynamic reference: " + key)
            elif len(by_id[key]) > 1:
                warnings[i].append("Ambiguous target: " + key)
            elif not by_id[key]:
                if not totals[key]:
                    warnings[i].append("Not found locally: " + key)
            else:
                j = by_id[key][0]
                kind = "exclude" if hit.form == "mutually_exclusive" else (
                    "any" if groups[hit.group] > 1 else "require")
                edges.append((j, i, kind))
                if kind != "exclude":
                    graph[i].add(j)
                elif i == j:
                    warnings[i].append("Self-exclusion")
    roots = components(graph)
    for i, deps in graph.items():
        if any(roots[i] == roots[j] for j in deps):
            warnings[i].append("Possible prerequisite cycle")
    for start in range(len(nodes)):
        path, seen = [], set()
        i = start
        while i not in coords:
            if i in seen:
                warnings[i].append("Relative position cycle")
                coords[i] = None
                break
            seen.add(i)
            a = nodes[i].attrs
            try:
                x, y = int(a["x"]), int(a["y"])
                if max(abs(x), abs(y)) > 10000:
                    raise ValueError
            except (KeyError, ValueError):
                warnings[i].append("Missing or unsupported coordinates")
                coords[i] = None
                break
            anchor = a.get("relative_position_id")
            if not anchor:
                coords[i] = x, y
                break
            if len(by_id[anchor]) != 1:
                warnings[i].append("Unresolved position anchor: " + anchor)
                coords[i] = None
                break
            path.append((i, x, y))
            i = by_id[anchor][0]
        base = coords[i]
        for k, x, y in reversed(path):
            if base is None:
                warnings[k].append("Position depends on unresolved anchor")
            else:
                base = base[0] + x, base[1] + y
            coords[k] = base
    # Keep every definition selectable even when scripts overlap.
    occupied = {}
    bottom = max((p[1] for p in coords.values() if p), default=0) + 2
    left = min((p[0] for p in coords.values() if p), default=0)
    fallback = 0
    for i in range(len(nodes)):
        p = coords[i]
        if p in occupied:
            warnings[i].append("Position overlaps " + nodes[occupied[p]].name)
            warnings[occupied[p]].append("Position overlaps " + nodes[i].name)
        if p is None or p in occupied:
            coords[i] = left + fallback % 6, bottom + fallback // 6
            fallback += 1
            warnings[i].append("Displayed below the tree")
        occupied[coords[i]] = i
    return coords, edges, warnings
