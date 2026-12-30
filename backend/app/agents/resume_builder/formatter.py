import os
import asyncio
from pathlib import Path
from typing import Dict, Any, Tuple, Optional
from uuid import uuid4

from docx import Document
from docx.shared import Inches, Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.style import WD_STYLE_TYPE

from app.config import get_settings
from app import constants as C
from app.agents.resume_builder.template_engine import template_engine

settings = get_settings()

OUTPUT_DIR = Path(C.RESUME_OUTPUT_DIR)
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


async def generate_pdf_docx(
    resume_data: Dict[str, Any], template_name: str = "modern"
) -> Tuple[str, str]:
    """Generate both PDF and DOCX from resume data."""
    pdf_path = await generate_pdf(resume_data, template_name)
    docx_path = await generate_docx(resume_data, template_name)
    return pdf_path, docx_path


async def generate_pdf(
    resume_data: Dict[str, Any],
    template_name: str = "modern",
    filename: Optional[str] = None,
) -> str:
    """Generate PDF using WeasyPrint from HTML template."""
    html_content = template_engine.render(template_name, resume_data)

    if not filename:
        filename = f"resume_{uuid4().hex[:8]}.pdf"
    filepath = OUTPUT_DIR / filename

    # Run in thread pool to avoid blocking
    loop = asyncio.get_event_loop()
    await loop.run_in_executor(None, _render_pdf_sync, html_content, str(filepath))

    return f"/static/resumes/{filename}"


def _render_pdf_sync(html_content: str, filepath: str):
    """Sync PDF rendering (run in executor). Lazy import: needs system pango libs."""
    from weasyprint import HTML, CSS

    HTML(string=html_content).write_pdf(
        filepath,
        stylesheets=[
            CSS(string=f"@page {{ size: A4; margin: {C.RESUME_PDF_PAGE_MARGIN}; }}")
        ],
    )


async def generate_docx(
    resume_data: Dict[str, Any], template_name: str = "modern"
) -> str:
    """Generate DOCX using python-docx."""
    filename = f"resume_{uuid4().hex[:8]}.docx"
    filepath = OUTPUT_DIR / filename

    loop = asyncio.get_event_loop()
    await loop.run_in_executor(None, _render_docx_sync, resume_data, str(filepath))

    return f"/static/resumes/{filename}"


def _render_docx_sync(resume_data: Dict[str, Any], filepath: str):
    """Sync DOCX rendering (run in executor)."""
    doc = Document()

    # Style configuration
    style = doc.styles["Normal"]
    font = style.font
    font.name = "Calibri"
    font.size = Pt(11)
    font.color.rgb = RGBColor(0x1A, 0x1A, 0x2E)

    # Heading styles
    for level in range(1, 4):
        heading_style = doc.styles[f"Heading {level}"]
        heading_style.font.name = "Calibri"
        heading_style.font.color.rgb = RGBColor(0x25, 0x63, 0xEB)
        if level == 1:
            heading_style.font.size = Pt(18)
            heading_style.font.bold = True
        elif level == 2:
            heading_style.font.size = Pt(14)
            heading_style.font.bold = True
        else:
            heading_style.font.size = Pt(12)
            heading_style.font.bold = True

    # Personal Info
    pi = resume_data.get("personal_info", {})
    if pi.get("name"):
        name_para = doc.add_paragraph()
        name_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = name_para.add_run(pi["name"])
        run.font.size = Pt(24)
        run.font.bold = True
        run.font.color.rgb = RGBColor(0x1A, 0x1A, 0x2E)

    if pi.get("title"):
        title_para = doc.add_paragraph()
        title_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = title_para.add_run(pi["title"])
        run.font.size = Pt(13)
        run.font.color.rgb = RGBColor(0x4B, 0x55, 0x63)

    # Contact info
    contact_parts = []
    if pi.get("email"):
        contact_parts.append(f"📧 {pi['email']}")
    if pi.get("phone"):
        contact_parts.append(f"📞 {pi['phone']}")
    if pi.get("location"):
        contact_parts.append(f"📍 {pi['location']}")
    if pi.get("linkedin"):
        contact_parts.append(f"🔗 {pi['linkedin']}")
    if pi.get("github"):
        contact_parts.append(f"💻 {pi['github']}")
    if pi.get("portfolio"):
        contact_parts.append(f"🌐 {pi['portfolio']}")

    if contact_parts:
        contact_para = doc.add_paragraph()
        contact_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = contact_para.add_run(" | ".join(contact_parts))
        run.font.size = Pt(10)
        run.font.color.rgb = RGBColor(0x6B, 0x72, 0x80)

    doc.add_paragraph()  # spacer

    # Horizontal line
    doc.add_paragraph("─" * 80).runs[0].font.color.rgb = RGBColor(0x25, 0x63, 0xEB)

    # Summary
    if resume_data.get("summary"):
        doc.add_heading("Professional Summary", level=2)
        doc.add_paragraph(resume_data["summary"])

    # Skills
    if resume_data.get("skills"):
        doc.add_heading("Skills", level=2)
        skills = resume_data["skills"]
        skill_names = [s["name"] if isinstance(s, dict) else str(s) for s in skills]
        # Add as a table for better formatting
        table = doc.add_table(rows=(len(skill_names) + 2) // 3, cols=3)
        table.style = "Table Grid"
        for i, skill in enumerate(skill_names):
            row = i // 3
            col = i % 3
            table.rows[row].cells[col].text = skill
        # Remove empty cells
        for row in table.rows:
            for cell in row.cells:
                if not cell.text:
                    cell._element.getparent().remove(cell._element)

    # Experience
    if resume_data.get("experience"):
        doc.add_heading("Experience", level=2)
        for exp in resume_data["experience"]:
            p = doc.add_paragraph()
            run = p.add_run(exp.get("role", ""))
            run.bold = True
            run.font.size = Pt(12)
            if exp.get("company"):
                run = p.add_run(f" @ {exp['company']}")
                run.font.size = Pt(12)
                run.font.color.rgb = RGBColor(0x25, 0x63, 0xEB)

            meta_parts = []
            if exp.get("dates"):
                meta_parts.append(exp["dates"])
            if exp.get("location"):
                meta_parts.append(exp["location"])
            if meta_parts:
                p = doc.add_paragraph()
                run = p.add_run(" | ".join(meta_parts))
                run.font.size = Pt(10)
                run.font.color.rgb = RGBColor(0x6B, 0x72, 0x80)

            for bullet in exp.get("bullets", []):
                p = doc.add_paragraph(bullet, style="List Bullet")
                p.paragraph_format.left_indent = Cm(1)

            if exp.get("technologies"):
                p = doc.add_paragraph()
                run = p.add_run("Technologies: ")
                run.bold = True
                run.font.size = Pt(10)
                run = p.add_run(", ".join(exp["technologies"]))
                run.font.size = Pt(10)
                run.font.color.rgb = RGBColor(0x4B, 0x55, 0x63)

    # Education
    if resume_data.get("education"):
        doc.add_heading("Education", level=2)
        for edu in resume_data["education"]:
            p = doc.add_paragraph()
            run = p.add_run(edu.get("degree", ""))
            run.bold = True
            if edu.get("field"):
                run = p.add_run(f" in {edu['field']}")
            if edu.get("school"):
                p = doc.add_paragraph()
                run = p.add_run(edu["school"])
                run.font.color.rgb = RGBColor(0x4B, 0x55, 0x63)
            if edu.get("dates"):
                p = doc.add_paragraph()
                run = p.add_run(edu["dates"])
                run.font.size = Pt(10)
                run.font.color.rgb = RGBColor(0x6B, 0x72, 0x80)

    # Projects
    if resume_data.get("projects"):
        doc.add_heading("Projects", level=2)
        for proj in resume_data["projects"]:
            p = doc.add_paragraph()
            run = p.add_run(proj.get("name", ""))
            run.bold = True
            run.font.size = Pt(11)
            if proj.get("description"):
                doc.add_paragraph(proj["description"])
            if proj.get("technologies"):
                p = doc.add_paragraph()
                run = p.add_run("Technologies: ")
                run.bold = True
                run.font.size = Pt(10)
                run = p.add_run(", ".join(proj["technologies"]))
                run.font.size = Pt(10)
            if proj.get("link"):
                p = doc.add_paragraph()
                run = p.add_run(f"Link: {proj['link']}")
                run.font.size = Pt(10)
                run.font.color.rgb = RGBColor(0x25, 0x63, 0xEB)

    # Certifications
    if resume_data.get("certifications"):
        doc.add_heading("Certifications", level=2)
        for cert in resume_data["certifications"]:
            p = doc.add_paragraph()
            run = p.add_run(cert.get("name", ""))
            run.bold = True
            details = []
            if cert.get("issuer"):
                details.append(cert["issuer"])
            if cert.get("date"):
                details.append(cert["date"])
            if details:
                run = p.add_run(f" - {' | '.join(details)}")
                run.font.color.rgb = RGBColor(0x4B, 0x55, 0x63)

    doc.save(filepath)


async def generate_pdf_with_retry(
    resume_data: Dict[str, Any], template_name: str = "modern", max_retries: int = 3
) -> str:
    """Generate PDF with retry logic for 502/503 errors."""
    import httpx
    from tenacity import retry, stop_after_attempt, wait_fixed, retry_if_exception_type

    @retry(
        stop=stop_after_attempt(max_retries),
        wait=wait_fixed(C.OVERLOAD_WAIT_SECONDS),
        retry=retry_if_exception_type(
            (httpx.HTTPStatusError, ConnectionError, TimeoutError)
        ),
        reraise=True,
    )
    async def _generate():
        return await generate_pdf(resume_data, template_name)

    return await _generate()


async def generate_docx_with_retry(
    resume_data: Dict[str, Any], template_name: str = "modern", max_retries: int = 3
) -> str:
    """Generate DOCX with retry logic for 502/503 errors."""
    import httpx
    from tenacity import retry, stop_after_attempt, wait_fixed, retry_if_exception_type

    @retry(
        stop=stop_after_attempt(max_retries),
        wait=wait_fixed(C.OVERLOAD_WAIT_SECONDS),
        retry=retry_if_exception_type(
            (httpx.HTTPStatusError, ConnectionError, TimeoutError)
        ),
        reraise=True,
    )
    async def _generate():
        return await generate_docx(resume_data, template_name)

    return await _generate()
