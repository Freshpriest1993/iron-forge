"""Read-only relationships across the selected source snapshot."""
from collections import Counter, defaultdict
from dataclasses import dataclass


@dataclass(frozen=True)
class Link:
    source: int
    hit: object
    status: str
    alternatives: int
    cycle: bool

    @property
    def target(self):
        return self.hit.kind, self.hit.value


def components(graph):
    """Iterative Kosaraju traversal for deep focus trees."""
    reverse = defaultdict(list)
    for node, children in graph.items():
        for child in children:
            reverse[child].append(node)
    seen, order = set(), []
    for root in graph:
        stack = [(root, False)]
        while stack:
            node, done = stack.pop()
            if done:
                order.append(node)
            elif node not in seen:
                seen.add(node)
                stack.append((node, True))
                stack.extend((child, False) for child in graph.get(node, ()))
    result = {}
    for root in reversed(order):
        stack = [root]
        while stack:
            node = stack.pop()
            if node not in result:
                result[node] = root
                stack.extend(reverse[node])
    return result


def analyze(index):
    counts = {key: sum(h.role == "definition" for _, h in rows)
              for key, rows in index.entries.items()}
    pending, graph, groups = [], defaultdict(set), Counter()
    for target, rows in index.entries.items():
        for pos, hit in rows:
            if hit.role != "reference":
                continue
            group = (pos, hit.file, hit.group)
            if hit.form == "prerequisite":
                groups[group] += 1
            status = ("Missing" if not counts[target] else
                      "Ambiguous" if counts[target] > 1 else "Resolved")
            trace = (hit.owner is not None and counts.get(hit.owner) == 1
                     and status == "Resolved" and hit.form != "mutually_exclusive")
            if trace:
                graph[hit.owner].add(target)
            pending.append((pos, hit, status, group, trace))
    roots = components(graph)
    return [Link(pos, hit, status, groups[group] if hit.form == "prerequisite" else 0,
                 trace and roots[hit.owner] == roots[hit.kind, hit.value])
            for pos, hit, status, group, trace in pending]
