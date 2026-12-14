"""Extract searchable text from documents without executing their contents."""

import re
from io import BytesIO
from pathlib import PurePath
from xml.etree import ElementTree
from zipfile import ZipFile

from pypdf import PdfReader


MAX_DOCUMENT_BYTES = 24 * 1024 * 1024
MAX_XML_BYTES = 8 * 1024 * 1024
MAX_DOCUMENT_TEXT = 48_000
MAX_DOCUMENT_PAGES = 100
TEXT_EXTENSIONS = {
    ".csv", ".htm", ".html", ".json", ".log", ".md", ".rst", ".tsv",
    ".txt", ".xml", ".yaml", ".yml",
}


def _collect(parts):
    remaining = MAX_DOCUMENT_TEXT
    lines = []
    for part in parts:
        if not part or not part.strip():
            continue
        line = part.strip()[:remaining]
        lines.append(line)
        remaining -= len(line) + 1
        if remaining <= 0:
            break
    return "\n".join(lines)


def _plain_text(data):
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _parts(archive, names):
    budget = MAX_XML_BYTES
    for name in names:
        info = archive.getinfo(name)
        if info.file_size > budget:
            break
        budget -= info.file_size
        yield ElementTree.fromstring(archive.read(info))


def _paragraph_text(element):
    return "".join(node.text or "" for node in element.iter() if node.tag.rsplit("}", 1)[-1] == "t")


def _xlsx_text(archive, names):
    shared = []
    if "xl/sharedStrings.xml" in names:
        for root in _parts(archive, ["xl/sharedStrings.xml"]):
            shared.extend(_paragraph_text(item) for item in root.findall(".//{*}si"))
    sheets = sorted(name for name in names if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", name))
    for root in _parts(archive, sheets):
        for row in root.findall(".//{*}row"):
            values = []
            for cell in row.findall("{*}c"):
                value = cell.findtext("{*}v") or _paragraph_text(cell)
                if cell.get("t") == "s" and value.isdecimal():
                    position = int(value)
                    value = shared[position] if position < len(shared) else ""
                if value:
                    values.append(value)
            yield " ".join(values)


def _office_text(data, suffix):
    with ZipFile(BytesIO(data)) as archive:
        names = set(archive.namelist())
        if suffix == ".xlsx":
            return _collect(_xlsx_text(archive, names))
        if suffix == ".docx":
            relevant = [name for name in ("word/document.xml", "word/footnotes.xml", "word/endnotes.xml")
                        if name in names]
        else:
            relevant = sorted(name for name in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", name))
        return _collect(_paragraph_text(paragraph) for root in _parts(archive, relevant)
                        for paragraph in root.findall(".//{*}p"))


def extract_document_text(data: bytes, filename: str | None) -> str:
    if not data or len(data) > MAX_DOCUMENT_BYTES:
        return ""
    suffix = PurePath(filename or "").suffix.casefold()
    if suffix == ".pdf" or data.startswith(b"%PDF-"):
        reader = PdfReader(BytesIO(data))
        if reader.is_encrypted:
            return ""
        return _collect(page.extract_text() for page in reader.pages[:MAX_DOCUMENT_PAGES])
    if suffix in {".docx", ".xlsx", ".pptx"}:
        return _office_text(data, suffix)
    if suffix in TEXT_EXTENSIONS:
        if b"\x00" in data[:1024] and not data.startswith((b"\xff\xfe", b"\xfe\xff")):
            return ""
        return _plain_text(data).strip()[:MAX_DOCUMENT_TEXT]
    return ""
