"""Lightweight lnav-inspired highlighting, not the lnav rendering engine."""
import re
import zlib
from .LogHighlight import highlight_spans

PALETTE = {
    "timestamp": ("#b9bdc5", "#555555"),
    "error": ("#ff6464", "#b00020"),
    "warning": ("#e8c46d", "#805200"),
    "success": ("#79d88b", "#006b2a"),
    "ip": ("#54d3d0", "#007477"),
    "hex": ("#b8a0e8", "#65429a"),
    "path": ("#61d66d", "#087b25"),
    "quoted": ("#9bd77b", "#387000"),
    "key": ("#81c7ce", "#286b73"),
    "number": ("#9fc5ff", "#315ca8"),
    "pid": ("#c5a1ee", "#653f92"),
    "sql": ("#d6a8ef", "#753b91"),
    "xml": ("#e2a76f", "#8b4b12"),
}
IDENTIFIERS = (("#d9ab83", "#80502a"), ("#9fc8eb", "#285a90"),
               ("#b5ca78", "#546b12"), ("#d49bbd", "#8e386a"),
               ("#80c9b9", "#17685a"), ("#b7a6e5", "#604399"))
HEADER = re.compile(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d  \w+\s+ (.*?): ")
EXTRA = (
    ("pid", re.compile(r"\[\d+\]")),
    ("sql", re.compile(r"\b(?:SELECT|INSERT|UPDATE|DELETE|FROM|WHERE|JOIN|CREATE|ALTER|DROP)\b")),
    ("xml", re.compile(r"</?[A-Za-z][^<>]*>")),
    ("ip", re.compile(r"(?<![\w:])(?:[0-9a-fA-F]{0,4}:){2,}[0-9a-fA-F]{0,4}(?![\w:])")),
    ("number", re.compile(
        r"(?<![\w.,])[-+]?(?:\d+(?:[.,]\d+)*|[.,]\d+)"
        r"(?:[eE][-+]?\d+)?"
        r"(?:[ \t]?(?:[KMGTPE]i?B(?:/s)?|[KMGTPE](?:/s)?|B(?:/s)?|"
        r"ns|us|µs|ms|s|min|h|Hz|kHz|MHz|GHz|mV|V|mA|A|W|°C|%))?"
        r"(?![\w]|[.,]\d)", re.IGNORECASE)),
)

def spans(line):
    occupied = bytearray(len(line))
    result = []
    def add(start, end, tag):
        if start < end and not any(occupied[start:end]):
            occupied[start:end] = b"\x01" * (end - start)
            result.append((start, end, tag))
    for start, end, tag in highlight_spans(line):
        add(start, end, tag)
    header = HEADER.match(line)
    if header:
        for token in re.finditer(r"[\w.@-]+", header.group(1)):
            if token.group().isdigit():
                continue
            start = header.start(1) + token.start()
            index = zlib.crc32(token.group().encode()) % len(IDENTIFIERS)
            add(start, start + len(token.group()), "id" + str(index))
    for tag, pattern in EXTRA:
        for match in pattern.finditer(line):
            add(match.start(), match.end(), tag)
    return sorted(result)
