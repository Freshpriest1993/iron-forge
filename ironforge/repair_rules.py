"""Repair rules produce reviewable proposals. Only registered byte transforms can write."""
import codecs
from dataclasses import dataclass
from difflib import unified_diff
from hashlib import sha256
from pathlib import PurePosixPath
import re


@dataclass(frozen=True)
class Finding:
    code: str
    file: str
    line: int | None
    evidence: str
    symbol_id: str = ""


@dataclass(frozen=True)
class Proposal:
    root: str
    finding: Finding
    classification: str
    explanation: str
    confidence: str
    side_effects: str
    validation: str
    before: bytes = b""
    after: bytes = b""

    @property
    def fingerprint(self):
        return sha256(self.before).hexdigest()

    def patch(self):
        if self.classification != "Deterministic":
            return ""
        name = self.finding.file
        # Unified patches use LF record boundaries. Keep CR and Unicode separators as data.
        def patch_lines(data):
            chunks = data.decode("utf-8").split("\n")
            return [part + "\n" for part in chunks[:-1]] + ([chunks[-1]] if chunks[-1] else [])

        lines = unified_diff(patch_lines(self.before), patch_lines(self.after),
                             f"a/{name}", f"b/{name}")
        return "".join(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n"
                       for line in lines)


BOM_RULE = "encoding.double_utf8_bom"


def encoding_finding(name, data):
    path = PurePosixPath(name)
    if not path.parts or path.parts[0].lower() != "localisation" or not data.startswith(codecs.BOM_UTF8 * 2):
        return None
    match = re.search(r"_(l_[a-z_]+)\.yml$", path.name, re.I)
    if not match:
        return None
    body = data[6:].decode("utf-8")
    if "\x00" in body or not re.match(re.escape(match[1]) + r":[ \t]*(?:#[^\r\n]*)?(?:\r\n|\r|\n|$)", body):
        return None
    return Finding(BOM_RULE, name, 1, "Two leading EF BB BF signatures precede the matching language header.")


def remove_double_bom(name, data):
    if not encoding_finding(name, data):
        raise ValueError("The reviewed double-BOM rule no longer matches this file.")
    return data[len(codecs.BOM_UTF8):]


def add_signature(name, data):
    from .localisation import normalize, MISSING
    return normalize(name, data, MISSING)


def reduce_signatures(name, data):
    from .localisation import normalize, EXCESS
    return normalize(name, data, EXCESS)


TRANSFORMS = {BOM_RULE: remove_double_bom, "encoding.missing_utf8_bom": add_signature,
              "encoding.excess_utf8_bom": reduce_signatures}


def propose(project, finding):
    from .project_paths import read_source
    if finding not in project.findings:
        raise ValueError("Select a finding from the current scan.")
    eligible = project.origin == "selected project" and "descriptor.mod" in project.descriptors
    if eligible and finding.code in TRANSFORMS:
        before = read_source(project.root, finding.file)
        after = TRANSFORMS[finding.code](finding.file, before)
        return Proposal(str(project.root), finding, "Deterministic",
                        "Keep exactly one leading UTF-8 BOM and preserve all text bytes.",
                        "High: exact byte signature, strict UTF-8 body and matching language header.",
                        "Atomically replaces the file entry. Its hash, timestamp and filesystem metadata may change.",
                        "Verify one BOM, identical remaining bytes, and the committed SHA-256 digest.",
                        before, after)
    assisted = finding.code.startswith(("duplicate.", "syntax.")) or finding.code == BOM_RULE
    return Proposal(str(project.root), finding, "Assisted" if assisted else "Manual investigation",
                    "Inspect declarations, references and mod load order before selecting a correction.",
                    "Evidence identifies a review point; a unique edit has not been established.",
                    "An inferred edit could change gameplay, localisation or dependency behavior.",
                    "Review ownership and intent, then compare a fresh in-game log.")
