"""Bounded structural checks for original evidence. No formula or document execution."""

import csv
from io import BytesIO, StringIO
from pathlib import PurePosixPath
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile
from zlib import error as ZlibError

from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException
from ledger import LedgerError
from PIL import Image
from pypdf import PdfReader
from pypdf.errors import PyPdfError

MIB = 1024 * 1024
MAX_FILE_BYTES = 10 * MIB
MAX_SESSION_BYTES = 100 * MIB
MAX_SESSION_FILES = 25
MAX_ROWS = 100_000
MAX_PDF_PAGES = 50
MAX_IMAGE_PIXELS = 20_000_000
WORKBOOK_CONTENT = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"
SHEET_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
FILE_FORMATS = {
    ".pdf": "pdf",
    ".png": "png",
    ".jpeg": "jpeg",
    ".jpg": "jpeg",
    ".csv": "csv",
    ".xlsx": "xlsx",
}


def invalid_file() -> LedgerError:
    return LedgerError(415, "INVALID_EVIDENCE_FORMAT", "প্রমাণের ফাইলটি সমর্থিত নয় অথবা তথ্য ক্ষতিগ্রস্ত।")


def evidence_limit() -> LedgerError:
    return LedgerError(413, "EVIDENCE_LIMIT", "প্রমাণের ফাইলটি অনুমোদিত সীমা ছাড়িয়েছে।")


def check_pdf(data: bytes) -> None:
    if not data.startswith(b"%PDF-") or not data.rstrip().endswith(b"%%EOF"):
        raise invalid_file()
    reader = PdfReader(BytesIO(data), strict=True)
    if reader.is_encrypted:
        raise invalid_file()
    declared = reader.root_object["/Pages"].get("/Count")
    if isinstance(declared, int) and declared > MAX_PDF_PAGES:
        raise evidence_limit()
    count = len(reader.pages)
    if count > MAX_PDF_PAGES:
        raise evidence_limit()
    if not count:
        raise invalid_file()


def check_image(data: bytes, file_format: str) -> None:
    with Image.open(BytesIO(data), formats=[file_format.upper()]) as image:
        if image.width * image.height > MAX_IMAGE_PIXELS:
            raise evidence_limit()
        if getattr(image, "n_frames", 1) != 1:
            raise invalid_file()
        image.verify()
    with Image.open(BytesIO(data), formats=[file_format.upper()]) as image:
        image.load()


def check_csv(data: bytes) -> None:
    if data.startswith((b"%PDF-", b"PK\x03\x04")):
        raise invalid_file()
    decoded = data.decode("utf-8-sig")
    if not decoded.strip() or any(ord(char) < 32 and char not in "\t\r\n" for char in decoded):
        raise invalid_file()
    for rows, row in enumerate(csv.reader(StringIO(decoded, newline=""), strict=True), start=1):
        if rows > MAX_ROWS or len(row) > 4096:
            raise evidence_limit()


def check_xlsx(data: bytes) -> None:
    with ZipFile(BytesIO(data)) as archive:
        files = archive.infolist()
        if len(files) > 2000 or sum(item.file_size for item in files) > 100 * MIB:
            raise evidence_limit()
        names = set()
        for item in files:
            path = item.filename
            key = path.casefold()
            if (
                not path
                or path.startswith("/")
                or "\\" in path
                or ".." in PurePosixPath(path).parts
                or key in names
                or item.flag_bits & 1
                or any(
                    part in key
                    for part in (
                        "vbaproject",
                        "macrosheet",
                        "/externallinks/",
                        "/embeddings/",
                        "/activex/",
                    )
                )
            ):
                raise invalid_file()
            names.add(key)
        if not {"[content_types].xml", "xl/workbook.xml", "xl/_rels/workbook.xml.rels"} <= names:
            raise invalid_file()
        workbook_sheet_ids = set()
        worksheet_relationships = {}
        actual_sheets = set()
        valid_content = False
        rows = 0
        for item in files:
            if not item.filename.endswith((".xml", ".rels")):
                continue
            with archive.open(item) as stream:
                events = ElementTree.iterparse(stream, events=("start", "end"))
                _event, root = next(events)
                is_sheet = root.tag == SHEET_NS + "worksheet"
                if is_sheet:
                    actual_sheets.add(item.filename)
                if item.filename == "xl/workbook.xml" and root.tag != SHEET_NS + "workbook":
                    raise invalid_file()
                for event, element in events:
                    if event != "end":
                        continue
                    attrs = element.attrib
                    if item.filename == "xl/workbook.xml" and element.tag == SHEET_NS + "sheet":
                        sheet_id = attrs.get(REL_NS + "id")
                        if not sheet_id or sheet_id in workbook_sheet_ids:
                            raise invalid_file()
                        workbook_sheet_ids.add(sheet_id)
                    if (
                        item.filename.endswith(".rels")
                        and attrs.get("TargetMode", "").casefold() == "external"
                    ):
                        raise invalid_file()
                    if item.filename == "[Content_Types].xml":
                        content_type = attrs.get("ContentType", "")
                        if "macro" in content_type.casefold() or "vba" in content_type.casefold():
                            raise invalid_file()
                        if (
                            attrs.get("PartName") == "/xl/workbook.xml"
                            and content_type == WORKBOOK_CONTENT
                        ):
                            valid_content = True
                    if item.filename == "xl/_rels/workbook.xml.rels" and attrs.get(
                        "Type", ""
                    ).endswith("/worksheet"):
                        target = attrs.get("Target", "")
                        relation_id = attrs.get("Id")
                        if not relation_id or relation_id in worksheet_relationships:
                            raise invalid_file()
                        worksheet_relationships[relation_id] = (
                            target.lstrip("/") if target.startswith("/") else "xl/" + target
                        )
                    if is_sheet and element.tag == SHEET_NS + "row":
                        rows += 1
                        if rows > MAX_ROWS:
                            raise evidence_limit()
                    element.clear()
        if (
            not valid_content
            or not workbook_sheet_ids
            or not workbook_sheet_ids <= worksheet_relationships.keys()
            or any(
                worksheet_relationships[sheet_id] not in actual_sheets
                for sheet_id in workbook_sheet_ids
            )
            or archive.testzip()
        ):
            raise invalid_file()


def validate_evidence(filename: str, data: bytes) -> str:
    if len(data) > MAX_FILE_BYTES:
        raise evidence_limit()
    file_format = FILE_FORMATS.get(PurePosixPath(filename).suffix.casefold())
    if not data or file_format is None:
        raise invalid_file()
    try:
        if file_format == "pdf":
            check_pdf(data)
        elif file_format in {"png", "jpeg"}:
            check_image(data, file_format)
        elif file_format == "csv":
            check_csv(data)
        else:
            check_xlsx(data)
    except Image.DecompressionBombError:
        raise evidence_limit() from None
    except (
        PyPdfError,
        BadZipFile,
        ZlibError,
        DefusedXmlException,
        ParseError,
        csv.Error,
        ValueError,
        OSError,
        RuntimeError,
        KeyError,
        RecursionError,
        StopIteration,
        TypeError,
        IndexError,
    ):
        raise invalid_file() from None
    return file_format
