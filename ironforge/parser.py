"""Read log bytes without silent character replacement and identify records."""

import codecs
from dataclasses import dataclass
from pathlib import Path
import re


@dataclass
class Record:
    log_line: int
    timestamp: str | None
    source_file: str | None
    source_line: int | None
    context: tuple[str, ...]
    message: str
    raw: str

    @property
    def game_date(self) -> str | None:
        return next((tag for tag in self.context if GAME_DATE.fullmatch(tag)), None)

    @property
    def kind(self) -> str:
        if self.source_file is not None:
            return "engine_record"
        if self.timestamp is not None:
            return "game_date_record"
        return "unparsed"


GAME_DATE = re.compile(r"[0-9]{4}\.(?:0[1-9]|1[0-2])\.(?:0[1-9]|[12][0-9]|3[01])\.(?:[01][0-9]|2[0-3])")
HEADER = re.compile(
    r"^\[(?P<time>(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:[.,]\d{1,6})?)\]"
    r"(?:"
    r"(?P<context>(?:\[[^\]\r\n]*\])*)\[(?P<file>[^\[\]\r\n]+?):(?P<line>[0-9]{1,10})\]"
    rf"|\[(?P<date_tag>no_game_date|{GAME_DATE.pattern})\]"
    r"):[ \t]?(?P<message>.*)$"
)


def read_log(path: Path, encoding: str | None = None) -> tuple[str, str]:
    data = path.read_bytes()
    requested = codecs.lookup(encoding).name if encoding else None
    # Check UTF-32 first because the little-endian mark starts with the UTF-16 mark.
    for marker, byte_encoding, bom_decoder in (
        (codecs.BOM_UTF32_LE, "utf-32-le", "utf-32"),
        (codecs.BOM_UTF32_BE, "utf-32-be", "utf-32"),
        (codecs.BOM_UTF8, "utf-8", "utf-8-sig"),
        (codecs.BOM_UTF16_LE, "utf-16-le", "utf-16"),
        (codecs.BOM_UTF16_BE, "utf-16-be", "utf-16"),
    ):
        if data.startswith(marker):
            if requested and requested not in (byte_encoding, bom_decoder):
                raise ValueError(f"{byte_encoding} byte-order mark conflicts with --encoding {encoding}")
            return data.decode(bom_decoder), requested or bom_decoder
    if requested:
        return data.decode(requested), requested
    if b"\x00" in data:
        raise ValueError("NUL bytes in input. For BOM-less Unicode, supply --encoding.")
    try:
        return data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return data.decode("cp1252"), "cp1252"


def parse_records(text: str) -> list[Record]:
    records = []
    header = None
    lines: list[str] = []
    start = 0

    def finish() -> None:
        if not lines:
            return
        raw = "\n".join(lines)
        if header is None:
            records.append(Record(start, None, None, None, (), raw, raw))
        else:
            message = "\n".join([header["message"], *lines[1:]])
            if header["date_tag"] is not None:
                context = (header["date_tag"],)
                source_line = None
            else:
                context = tuple(re.findall(r"\[([^\]]*)\]", header["context"]))
                source_line = int(header["line"])
            records.append(Record(start, header["time"], header["file"],
                                  source_line, context, message, raw))

    # Preserve internal blank lines and normalize platform line endings.
    physical = re.split(r"\r\n|\r|\n", text)
    if physical[-1] == "":
        physical.pop()
    for number, line in enumerate(physical, 1):
        match = HEADER.fullmatch(line)
        if match or line.startswith("[") or not lines:
            if not lines and not line.strip():
                continue
            finish()
            start, header, lines = number, match, [line]
        else:
            lines.append(line)
    finish()
    return records
