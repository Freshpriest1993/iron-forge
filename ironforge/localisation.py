"""Conservative HOI4 localisation checks. Preserve the original payload bytes."""
from codecs import BOM_UTF8
from pathlib import PurePosixPath
import re

from .project_paths import MAX_SOURCE
from .repair_rules import Finding, encoding_finding

MISSING = "encoding.missing_utf8_bom"
EXCESS = "encoding.excess_utf8_bom"
COLON = "syntax.missing_localisation_colon"
HEADER = "syntax.localisation_header"
DUPLICATE = "duplicate.localisation_key"
KEY = r"[\w.-]+"
ENTRY = re.compile(rf'^[ \t]*({KEY})[ \t]*:[ \t]*[0-9]*[ \t]*"')
NO_COLON = re.compile(rf'^[ \t]*({KEY})[ \t]+(?:[0-9]+[ \t]+)?"')
HEADER_LINE = re.compile(r"(l_[a-z_]+)(:?)[ \t]*(?:#.*)?")


def inspect(name, data):
    path = PurePosixPath(name)
    match = re.search(r"_(l_[a-z_]+)\.yml$", path.name, re.I)
    if not match or path.parts[0].lower() != "localisation":
        return
    language = match[1].lower()
    n = 0
    while data.startswith(BOM_UTF8, n):
        n += 3
    try:
        body = data[n:].decode("utf-8")
        if "\x00" in body:
            raise ValueError
    except ValueError:
        yield Finding("encoding.invalid_localisation", name, 1, "Check encoding and embedded NUL bytes.")
        return
    lines = enumerate(re.split(r"\r\n?|\n", body), 1)
    first, header = next(((i, s) for i, s in lines if s.strip() and not s.lstrip().startswith("#")), (1, ""))
    parsed = HEADER_LINE.fullmatch(header)
    if not parsed or parsed[1] != language:
        yield Finding(HEADER, name, first, f"Expected {language}: from the filename. Check language and filename.")
        return
    if not parsed[2]:
        yield Finding(COLON, name, first, f"Missing colon after {language}.")
    elif first == 1:
        if n == 0:
            yield Finding(MISSING, name, 1, "UTF-8 language header has no leading signature.")
        elif n == 6:
            finding = encoding_finding(name, data)
            if finding:
                yield finding
        elif n > 6:
            yield Finding(EXCESS, name, 1, f"Found {n // 3} leading UTF-8 signatures.")
    seen = {}
    for i, line in lines:
        entry = ENTRY.match(line)
        if entry:
            key = entry[1]
            if key in seen:
                yield Finding(DUPLICATE, name, i, f"{key} first appears on line {seen[key]}. Review both entries.")
            else:
                seen[key] = i
        elif NO_COLON.match(line):
            yield Finding(COLON, name, i, "Possible missing colon after the key. Check the key and version.")


def normalize(name, data, rule):
    finding = next(inspect(name, data), None)
    if not finding or finding.code != rule or rule not in (MISSING, EXCESS):
        raise ValueError("Signature or language header no longer matches the reviewed rule.")
    offset = 0
    while data.startswith(BOM_UTF8, offset):
        offset += 3
    result = BOM_UTF8 + data[offset:]
    if len(result) > MAX_SOURCE:
        raise ValueError("Repair would exceed the file inspection limit.")
    return result
