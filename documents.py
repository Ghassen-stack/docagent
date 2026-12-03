"""Import (PDF, DOCX, TXT) et export (DOCX, PDF, JSON, TXT)."""
import html
import io
import json
import zipfile

import pymupdf
from docx import Document

MAX_CHARS = 40000


def extract(name: str, data: bytes) -> str:
    kind = name.lower().rsplit(".", 1)[-1]
    if kind == "pdf":
        with pymupdf.open(stream=data, filetype="pdf") as pdf:
            if pdf.page_count > 50:
                raise ValueError("PDF limité à 50 pages.")
            text = "\n".join(page.get_text() for page in pdf)
    elif kind == "docx":
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if sum(i.file_size for i in archive.infolist()) > 30_000_000:
                raise ValueError("DOCX trop volumineux une fois décompressé.")
        doc = Document(io.BytesIO(data))
        lines = [p.text for p in doc.paragraphs]
        lines += [" | ".join(c.text for c in row.cells) for table in doc.tables for row in table.rows]
        text = "\n".join(lines)
    elif kind in ("txt", "md"):
        text = data.decode("utf-8-sig", errors="replace")
    else:
        raise ValueError("Formats acceptés : PDF, DOCX, TXT, MD.")
    text = "".join(c for c in text if c in "\n\t" or c >= " ").strip()
    if not text:
        raise ValueError("Aucun texte trouvé (un PDF scanné n'est pas pris en charge).")
    return text


def export(kind: str, text: str, report: dict | None, issues: list) -> tuple[bytes, str]:
    report = report or {}
    sections = []
    if report:
        sections.append(("Synthèse", [str(report.get("summary", ""))]))
        sections.append(("Points clés", [f"- {p}" for p in report.get("key_points", [])]))
        sections.append(("Fiche structurée", [f"{f.get('label', '')} : {f.get('value', '')}"
                                              for f in report.get("fields", []) if isinstance(f, dict)]))
    if issues:
        sections.append(("Points à vérifier", [f"- {i.get('message', '')}" for i in issues if isinstance(i, dict)]))
    title = str(report.get("title") or "Document DocAgent")
    clean = "".join(c for c in text if c in "\n\t" or c >= " ")

    if kind == "json":
        payload = {"title": title, "text": clean, "report": report, "issues": issues}
        return json.dumps(payload, ensure_ascii=False, indent=2).encode(), "application/json"
    if kind == "txt":
        parts = [clean] + [f"\n{head}\n" + "\n".join(lines) for head, lines in sections]
        return "\n".join(parts).encode(), "text/plain; charset=utf-8"
    if kind == "docx":
        doc = Document()
        doc.add_heading(title, 0)
        for line in clean.split("\n"):
            doc.add_paragraph(line)
        for head, lines in sections:
            doc.add_heading(head, 1)
            for line in lines:
                doc.add_paragraph(line)
        out = io.BytesIO()
        doc.save(out)
        return out.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    if kind == "pdf":
        body = f"<h1>{html.escape(title)}</h1>" + "".join(f"<p>{html.escape(l)}</p>" for l in clean.split("\n"))
        for head, lines in sections:
            body += f"<h2>{html.escape(head)}</h2>" + "".join(f"<p>{html.escape(l)}</p>" for l in lines)
        out = io.BytesIO()
        writer = pymupdf.DocumentWriter(out)
        story = pymupdf.Story(body, user_css="body{font-family:sans-serif;font-size:11pt}")
        page = pymupdf.paper_rect("a4")
        more = True
        while more:
            device = writer.begin_page(page)
            more, _ = story.place(page + (50, 50, -50, -50))
            story.draw(device)
            writer.end_page()
        writer.close()
        return out.getvalue(), "application/pdf"
    raise ValueError("Format d'export inconnu.")
