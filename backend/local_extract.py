"""Local extraction of inert CSV/XLSX rows and selectable PDF page text."""

import csv
import json
import logging
from io import BytesIO, StringIO
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile

from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException
from evidence_formats import MAX_ROWS, REL_NS, SHEET_NS
from pypdf import PdfReader
from pypdf.errors import PyPdfError

MAX_RECORD_BYTES = 32 * 1024
MAX_OUTPUT_BYTES = 16 * 1024 * 1024


class ExtractionLimit(Exception):
    pass


def csv_rows(data: bytes):
    reader = csv.reader(StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    previous = 0
    for ordinal, row in enumerate(reader, start=1):
        yield (
            {"row": ordinal, "line_from": previous + 1, "line_to": reader.line_num},
            {"cells": row},
        )
        previous = reader.line_num


def shared_strings(archive: ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in archive.namelist():
        return []
    strings = []
    used = 0
    with archive.open("xl/sharedStrings.xml") as stream:
        for _, item in ElementTree.iterparse(stream, events=("end",)):
            if item.tag != SHEET_NS + "si":
                continue
            value = "".join(node.text or "" for node in item.iter(SHEET_NS + "t"))
            used += len(value.encode("utf-8")) + 1
            if used > MAX_OUTPUT_BYTES or len(strings) >= MAX_ROWS:
                raise ExtractionLimit()
            strings.append(value)
            item.clear()
    return strings


def worksheet_paths(archive: ZipFile):
    with archive.open("xl/_rels/workbook.xml.rels") as stream:
        relationships = {
            node.attrib["Id"]: node.attrib["Target"]
            for node in ElementTree.parse(stream).getroot()
            if node.attrib.get("Type", "").endswith("/worksheet")
        }
    with archive.open("xl/workbook.xml") as stream:
        workbook = ElementTree.parse(stream).getroot()
    for sheet in workbook.findall(f"{SHEET_NS}sheets/{SHEET_NS}sheet"):
        path = relationships[sheet.attrib[REL_NS + "id"]]
        yield sheet.attrib["name"], path.lstrip("/") if path.startswith("/") else "xl/" + path


def cell_value(cell, strings: list[str]) -> str:
    if (formula := cell.find(SHEET_NS + "f")) is not None:
        return "=" + (formula.text or "")
    if cell.get("t") == "inlineStr":
        return "".join(node.text or "" for node in cell.iter(SHEET_NS + "t"))
    value = cell.findtext(SHEET_NS + "v", "")
    if cell.get("t") == "s":
        index = int(value)
        if not 0 <= index < len(strings):
            raise ValueError("Invalid shared string index")
        return strings[index]
    return value


def xlsx_rows(data: bytes):
    with ZipFile(BytesIO(data)) as archive:
        strings = shared_strings(archive)
        for sheet, filename in worksheet_paths(archive):
            with archive.open(filename) as stream:
                ordinal = 0
                for _, row in ElementTree.iterparse(stream, events=("end",)):
                    if row.tag != SHEET_NS + "row":
                        continue
                    ordinal += 1
                    row_index = int(row.get("r", str(ordinal)))
                    if not 1 <= row_index <= 1_048_576:
                        raise ValueError("Invalid row index")
                    cells = [
                        {"ref": cell.get("r"), "value": cell_value(cell, strings)}
                        for cell in row.findall(SHEET_NS + "c")
                    ]
                    yield {"sheet": sheet, "row": row_index}, {"cells": cells}
                    row.clear()


def pdf_pages(data: bytes, ocr_pages: list[int]):
    reader = PdfReader(BytesIO(data), strict=True)
    for page_number, page in enumerate(reader.pages, start=1):
        content = page.extract_text().strip()
        if content:
            yield {"page": page_number}, {"text": content}
        else:
            ocr_pages.append(page_number)


def extract_local(file_format: str, data: bytes) -> tuple[list[tuple[dict, dict]], list[int]]:
    ocr_pages: list[int] = []
    if file_format in {"png", "jpeg"}:
        return [], [1]
    if file_format == "pdf":
        source = pdf_pages(data, ocr_pages)
    elif file_format == "xlsx":
        source = xlsx_rows(data)
    elif file_format == "csv":
        source = csv_rows(data)
    else:
        raise ValueError("Unsupported extraction format")
    records = []
    used = 0
    for locator, raw in source:
        size = len(json.dumps([locator, raw], ensure_ascii=False).encode("utf-8"))
        used += size
        if size > MAX_RECORD_BYTES or used > MAX_OUTPUT_BYTES or len(records) >= MAX_ROWS:
            raise ExtractionLimit()
        records.append((locator, raw))
    return records, ocr_pages


def child_extract(connection, file_format: str, data: bytes) -> None:
    logging.disable(logging.CRITICAL)
    try:
        try:
            records, pages = extract_local(file_format, data)
            result = {"records": records, "ocr_pages": pages}
        except ExtractionLimit:
            result = {"error_code": "EXTRACTION_LIMIT"}
        except (
            csv.Error,
            ParseError,
            DefusedXmlException,
            BadZipFile,
            PyPdfError,
            ValueError,
            KeyError,
            TypeError,
            IndexError,
        ):
            # Parser diagnostics can contain private content. Only send a stable code.
            result = {"error_code": "INVALID_EVIDENCE"}
        except Exception:  # noqa: BLE001 -- sanitize failures across the subprocess boundary
            result = {"error_code": "PARSER_INTERRUPTED", "retryable": True}
        connection.send(result)
    finally:
        connection.close()
