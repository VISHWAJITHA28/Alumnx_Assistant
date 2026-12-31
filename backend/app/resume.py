"""Reads a resume in memory and removes contact details before any model or portal sees it.

The file is never written to storage by this app, and its text is not saved.
"""
import io
import re
import zipfile

from docx import Document
from pypdf import PdfReader

MAX_PAGES = 12
MAX_CHARS = 20_000
MAX_UNZIPPED = 40 * 1024 * 1024


class ResumeError(ValueError):
    """The message is written for the user."""


def read_resume(filename: str, data: bytes) -> str:
    name = filename.lower()
    try:
        if name.endswith(".pdf") and data[:1024].lstrip().startswith(b"%PDF"):
            text = _read_pdf(data)
        elif name.endswith(".docx") and data.startswith(b"PK"):
            text = _read_docx(data)
        elif name.endswith(".doc"):
            raise ResumeError("That is an older Word format. Save it as .docx or PDF and send it again.")
        else:
            raise ResumeError("I can read PDF and Word (.docx) resumes. Please send one of those.")
    except ResumeError:
        raise
    except Exception as error:
        raise ResumeError("I couldn't open that file. It may be damaged or password protected.") from error
    if len(re.findall(r"\w+", text)) < 30:
        raise ResumeError("I couldn't find enough text in that file. If it is a scan, send a version with selectable text.")
    return text[:MAX_CHARS]


def _read_pdf(data: bytes) -> str:
    reader = PdfReader(io.BytesIO(data))
    if len(reader.pages) > MAX_PAGES:
        raise ResumeError(f"That file has more than {MAX_PAGES} pages. Please send just your resume.")
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def _read_docx(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if sum(item.file_size for item in archive.infolist()) > MAX_UNZIPPED:
            raise ResumeError("That Word file is too large to read.")
    document = Document(io.BytesIO(data))
    lines = [p.text for p in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            cells = dict.fromkeys(cell.text.strip() for cell in row.cells)  # merged cells repeat
            lines.append(" | ".join(filter(None, cells)))
    return "\n".join(lines)


EMAIL = re.compile(r"[\w.+-]+\s?@\s?[\w-]+(?:\.[\w-]+)+")
URL = re.compile(r"(?:https?://|www\.)\S+|\b(?:linkedin|github|gitlab|medium|twitter|x|leetcode|kaggle)\.com/\S+", re.I)
PHONE = re.compile(r"(?<![\w.])\+?\(?\d(?:(?:[ .-]|\) ?| ?\()?\d){9,13}(?!\d)")
LABELLED = re.compile(
    r"^.*\b(?:address|date of birth|d\.?o\.?b|father'?s name|mother'?s name|marital status|passport|aadhaa?r|pan(?: no| number)?)\b\s*[:\-].*$",
    re.I | re.M)
PINCODE = re.compile(r"\b[1-9]\d{2}\s?\d{3}\b(?=\s*(?:,|$|india))", re.I | re.M)
NOT_A_NAME = re.compile(
    r"resume|curriculum|vitae|engineer|developer|analyst|scientist|manager|summary|profile|objective|"
    r"designer|consultant|student|intern|experience|skills|education|contact", re.I)


def _hide_phone(match: re.Match) -> str:
    groups = re.findall(r"\d+", match[0])
    is_year_range = all(len(g) == 4 and g[:2] in ("19", "20") for g in groups)
    return match[0] if is_year_range else "[phone]"


def remove_contact_details(text: str) -> str:
    """Remove emails, phones, links, addresses, ID lines and the person's name.

    The name is taken from the top of the page, so unusual layouts can slip through.
    """
    name = None
    for line in [l.strip() for l in text.splitlines() if l.strip()][:3]:
        candidate = re.split(r"[|,•·]|\s{3,}", line)[0].strip()
        if re.fullmatch(r"[A-Za-z][A-Za-z.'-]*(?: [A-Za-z][A-Za-z.'-]*){1,3}", candidate) and not NOT_A_NAME.search(candidate):
            name = candidate
            break
    text = LABELLED.sub("[removed]", text)
    text = EMAIL.sub("[email]", text)
    text = URL.sub("[link]", text)
    text = PHONE.sub(_hide_phone, text)
    text = PINCODE.sub("[pin]", text)
    if name:
        text = re.sub(re.escape(name), "[name]", text, flags=re.I)
    return text


def hide_contacts(text: str) -> str:
    """For chat messages shown on the open dashboard. Unlike a resume, a message has no name line to look for."""
    return PHONE.sub(_hide_phone, URL.sub("[link]", EMAIL.sub("[email]", text)))
