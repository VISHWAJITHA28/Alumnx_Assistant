import io

import pytest
from docx import Document

from app.resume import ResumeError, read_resume, remove_contact_details

RESUME = """Asha Verma
AI Engineer | asha.verma@example.com | +91 98765 43210
linkedin.com/in/ashaverma  https://github.com/ashav
Address: 12 Lake Road, Hyderabad 500084
Experience
Python developer at Example Corp, 2019 - 2023. Led a team of 4 and cut costs by 30%.
Asha Verma built a RAG chatbot with FastAPI and LangGraph for 12000 users.
Education
B.Tech, 2015-2019
"""


def test_contact_details_are_removed_and_skills_kept():
    clean = remove_contact_details(RESUME)
    for secret in ("Asha", "Verma", "example.com", "98765", "ashav", "Lake Road", "500084"):
        assert secret not in clean
    for kept in ("Python", "2019 - 2023", "2015-2019", "12000", "FastAPI", "30%", "AI Engineer"):
        assert kept in clean


@pytest.mark.parametrize("phone", ["9876543210", "+91-9876543210", "(040) 2345 6789", "+1 415 555 0100", "98765-43210"])
def test_phone_formats(phone):
    assert not any(c.isdigit() for c in remove_contact_details(f"Call {phone} today"))


def test_docx_including_tables():
    d = Document()
    d.add_paragraph("Backend engineer with experience " * 12)
    d.add_table(1, 2).rows[0].cells[1].text = "Kubernetes"
    buffer = io.BytesIO()
    d.save(buffer)
    assert "Kubernetes" in read_resume("cv.docx", buffer.getvalue())


@pytest.mark.parametrize("name,data", [("cv.exe", b"MZ"), ("cv.pdf", b"not a pdf"), ("cv.doc", b"\xd0\xcf"), ("cv.docx", b"PKbroken"), ("cv.pdf", b"%PDF-1.4 broken")])
def test_bad_files_get_a_readable_error(name, data):
    with pytest.raises(ResumeError):
        read_resume(name, data)
