"""Recognize literal HOI IV ID assignments using their enclosing brace scopes."""
from dataclasses import dataclass
import re


EVENTS = {"country_event", "news_event", "unit_leader_event", "state_event", "operative_leader_event"}
FOCUS_BLOCKS = {"focus", "shared_focus", "joint_focus"}
FOCUS_EDGES = {"prerequisite", "mutually_exclusive"}
SYMBOL_KEYS = EVENTS | FOCUS_EDGES | {"focus", "id"}
LITERAL = {"focus": re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*"),
           "event": re.compile(r"(?:[A-Za-z0-9_]+\.)?[0-9]+")}


@dataclass(frozen=True)
class Symbol:
    kind: str
    value: str
    role: str
    form: str
    file: str
    line: int
    first_line: int
    lines: tuple[str, ...]
    owner: tuple[str, str] | None = None
    group: int = 0

    @property
    def excerpt(self):
        return self.lines[self.line - self.first_line]

    @property
    def context(self):
        return "\n".join(f"{n:>6}  {text}" for n, text in enumerate(self.lines, self.first_line))


def focus_scope(scope):
    return (len(scope) == 1 or len(scope) == 2 and scope[0] == "focus_tree") and scope[-1] in FOCUS_BLOCKS


def assignment_form(path, scope, key):
    """The same event keyword declares at an events-file root and calls inside effects."""
    if key not in SYMBOL_KEYS or not path.endswith(".txt"):
        return None
    if path.startswith("common/national_focus/"):
        if key == "id" and focus_scope(scope):
            return "focus", "definition", scope[-1]
        if key == "focus" and scope and scope[-1] in FOCUS_EDGES and focus_scope(scope[:-1]):
            return "focus", "reference", scope[-1]
        if key in FOCUS_EDGES and focus_scope(scope):
            return "focus", "unresolved", key
    if not path.startswith(("common/", "events/", "history/", "decisions/")):
        return None
    if any(block in {"desc", "description", "title", "text"} for block in scope):
        return None
    if key == "id" and scope and scope[-1] in EVENTS:
        if len(scope) == 1:
            if path.startswith("events/"):
                return "event", "definition", scope[-1]
        else:
            return "event", "reference", scope[-1]
    if key in EVENTS and scope:
        return "event", "reference", key
    return None


def record_symbol(symbols, form, value, file, number, lines, *, unsupported=False):
    kind, role, keyword = form
    if unsupported or not LITERAL[kind].fullmatch(value):
        role = "unresolved"
    first = max(1, number - 3)
    symbols.append(Symbol(kind, value, role, keyword, file, number, first,
                          tuple(lines[first-1:number+3])))
