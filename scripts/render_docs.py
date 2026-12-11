"""Build the seven consolidated, print-ready ForgeSight PDF deliverables."""

from __future__ import annotations

import re
import subprocess
import tempfile
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "pdf"

DOCUMENTS: dict[str, tuple[str, ...]] = {
    "ForgeSight_BRD": (
        "BRD_ForgeSight_AI.md",
        "User_Stories_ForgeSight_AI.md",
        "Requirements_Traceability_Matrix.md",
        "Novelty_and_Competitive_Research.md",
        "Dataset_Strategy.md",
    ),
    "ForgeSight_Architecture": (
        "Architecture_ForgeSight_AI.md",
        "Database_Design.md",
        "adr/ADR-0001-initial-technology-stack.md",
        "adr/ADR-0002-advisory-read-only-industrial-boundary.md",
        "adr/ADR-0003-provenance-and-license-gate.md",
    ),
    "ForgeSight_Technical_Specification": (
        "API_and_Integration_Specification.md",
        "AI_ML_Architecture.md",
        "Workflow_Specification.md",
        "Security_and_Governance.md",
    ),
    "ForgeSight_Development_Implementation": (
        "Project_Inventory.md",
        "Development_Roadmap.md",
        "M1_Implementation_Report.md",
        "../PROJECT_PROGRESS.md",
        "../DEVELOPMENT_LOG.md",
    ),
    "ForgeSight_Testing_Quality_Assurance": (
        "Testing_and_Acceptance.md",
        "Documentation_Audit_Report.md",
    ),
    "ForgeSight_Deployment_Operations": (
        "Deployment_Strategy.md",
        "Environment_Setup_Guide.md",
        "API_Keys_and_Service_Configuration.md",
    ),
    "ForgeSight_User_Guide": ("User_Guide.md",),
}


def inline(text: str) -> str:
    text = escape(text)
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', text)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", text)
    return text


def render(md: str) -> str:
    lines = md.splitlines()
    out: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip() or line.strip() == "---":
            i += 1
            continue
        if line.startswith("```"):
            lang = line[3:].strip()
            code: list[str] = []
            i += 1
            while i < len(lines) and not lines[i].startswith("```"):
                code.append(lines[i])
                i += 1
            label = "Architecture diagram source" if lang == "mermaid" else (lang or "Code")
            out.append(
                f'<div class="diagram"><b>{escape(label)}</b>'
                f'<pre>{escape(chr(10).join(code))}</pre></div>'
            )
            i += 1
            continue
        if line.startswith("|") and i + 1 < len(lines) and re.match(r"\s*\|?\s*:?-{2,}", lines[i + 1]):
            rows = [line]
            i += 2
            while i < len(lines) and lines[i].startswith("|"):
                rows.append(lines[i])
                i += 1
            out.append(
                '<table><thead><tr>'
                + "".join("<th>" + inline(c.strip()) + "</th>" for c in rows[0].strip("|").split("|"))
                + "</tr></thead><tbody>"
            )
            for row in rows[1:]:
                out.append("<tr>" + "".join("<td>" + inline(c.strip()) + "</td>" for c in row.strip("|").split("|")) + "</tr>")
            out.append("</tbody></table>")
            continue
        heading = re.match(r"^(#{1,6})\s+(.*)$", line)
        if heading:
            level = len(heading.group(1))
            title = heading.group(2)
            slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
            out.append(f'<h{level} id="{escape(slug)}">{inline(title)}</h{level}>')
            i += 1
            continue
        if line.startswith("> "):
            out.append("<blockquote>" + inline(line[2:]) + "</blockquote>")
            i += 1
            continue
        if re.match(r"^\s*[-*] ", line):
            items: list[str] = []
            while i < len(lines) and re.match(r"^\s*[-*] ", lines[i]):
                items.append("<li>" + inline(re.sub(r"^\s*[-*] ", "", lines[i])) + "</li>")
                i += 1
            out.append("<ul>" + "".join(items) + "</ul>")
            continue
        if re.match(r"^\s*\d+\. ", line):
            items = []
            while i < len(lines) and re.match(r"^\s*\d+\. ", lines[i]):
                items.append("<li>" + inline(re.sub(r"^\s*\d+\. ", "", lines[i])) + "</li>")
                i += 1
            out.append("<ol>" + "".join(items) + "</ol>")
            continue
        paragraph = [line.strip()]
        i += 1
        while i < len(lines) and lines[i].strip() and not lines[i].startswith(("#", "|", "```", "> ")) and not re.match(r"^\s*(?:[-*] |\d+\. )", lines[i]):
            paragraph.append(lines[i].strip())
            i += 1
        out.append("<p>" + inline(" ".join(paragraph)) + "</p>")
    return "\n".join(out)


def title_for(path: Path) -> str:
    return path.stem.replace("_", " ").replace("-", " ")


def make_html(output_name: str, sources: tuple[str, ...]) -> str:
    sections: list[tuple[str, str]] = []
    for source_name in sources:
        path = (ROOT / "docs" / source_name).resolve()
        if not path.is_relative_to(ROOT.resolve()) or not path.is_file():
            raise FileNotFoundError(f"Documentation source missing or outside repository: {source_name}")
        source = path.read_text(encoding="utf-8")
        if source_name.endswith("PROJECT_PROGRESS.md"):
            source = re.sub(r"^# .*$", "# Project Progress and Milestones", source, count=1, flags=re.MULTILINE)
        if source_name.endswith("DEVELOPMENT_LOG.md"):
            source = re.sub(r"^# .*$", "# Development Log", source, count=1, flags=re.MULTILINE)
        sections.append((title_for(path), render(source)))
    cover_title = output_name.replace("ForgeSight_", "").replace("_", " ")
    toc = "<h1>Contents</h1><ol class=\"toc\">" + "".join(
        f'<li><a href="#doc-{index}">{escape(title)}</a></li>' for index, (title, _) in enumerate(sections)
    ) + "</ol>"
    body = [f'<header class="cover"><div class="brand">FORGESIGHT AI</div><h1>{escape(cover_title)}</h1><p>Engineering deliverable · Evidence-based project baseline</p></header>', toc]
    body.extend(f'<section class="source-section" id="doc-{index}">{content}</section>' for index, (_, content) in enumerate(sections))
    return f'''<!doctype html><html><head><meta charset="utf-8"><title>{escape(cover_title)}</title>
<style>
@page {{ size:A4; margin:18mm 17mm 20mm; @bottom-left {{ content:"ForgeSight AI · Controlled project documentation"; color:#60727a; font:8pt Arial; }} @bottom-right {{ content:"Page " counter(page); color:#60727a; font:8pt Arial; }} }}
*{{box-sizing:border-box}} body{{font:9.5pt/1.48 Arial,sans-serif;color:#263740}} .cover{{height:235mm;display:flex;flex-direction:column;justify-content:center;break-after:page;border-top:7pt solid #287a70;padding:18mm}} .brand{{font-size:11pt;letter-spacing:2pt;font-weight:bold;color:#287a70}} .cover h1{{font-size:32pt;color:#12394a;border:0;margin:28pt 0 10pt}} .cover p{{font-size:12pt;color:#536b72}} h1{{font-size:23pt;color:#12394a;border-bottom:2pt solid #3c9182;padding-bottom:8pt;margin:0 0 15pt}} h2{{font-size:16pt;color:#1c5c67;margin:20pt 0 7pt;break-after:avoid}} h3{{font-size:12pt;color:#287a70;margin:14pt 0 5pt;break-after:avoid}} h4{{font-size:10pt;break-after:avoid}} p{{margin:5pt 0 8pt;orphans:3;widows:3}} ul,ol{{padding-left:19pt;margin:4pt 0 9pt}} li{{margin:2pt 0}} table{{border-collapse:collapse;width:100%;margin:9pt 0 13pt;font-size:7.6pt;line-height:1.3;table-layout:auto}} thead{{display:table-header-group}} tr{{break-inside:avoid}} th{{background:#12394a;color:#fff;text-align:left}} th,td{{border:.5pt solid #b8c7cd;padding:4.5pt;vertical-align:top;overflow-wrap:anywhere}} tr:nth-child(even) td{{background:#f1f6f6}} code{{font:8.5pt Consolas,monospace;background:#f2f5f5;padding:1pt 2pt}} .diagram{{border:1pt solid #c8d8d7;border-left:4pt solid #287a70;background:#f4f8f7;padding:8pt;margin:10pt 0;break-inside:avoid}} .diagram b{{font-size:8pt;color:#287a70;text-transform:uppercase;letter-spacing:.5pt}} pre{{font:7.2pt/1.35 Consolas,monospace;white-space:pre-wrap;overflow-wrap:anywhere}} blockquote{{border-left:2pt solid #91adae;padding-left:10pt;color:#52646a}} a{{color:#176b87;text-decoration:none}} .toc{{font-size:11pt;line-height:1.9}} .source-section{{break-before:page}} .source-section h1:first-child{{margin-top:0}} .source-section table{{break-inside:auto}} .source-section tr{{break-inside:avoid}}
</style></head><body>{''.join(body)}</body></html>'''


def export_pdf(html_path: Path, pdf_path: Path) -> None:
    script = """const { chromium } = require('playwright'); (async()=>{ const b=await chromium.launch({headless:true}); try { const p=await b.newPage(); await p.goto('file:///'+process.argv[1].replaceAll('\\\\','/'),{waitUntil:'load'}); await p.pdf({path:process.argv[2],format:'A4',printBackground:true,preferCSSPageSize:true,displayHeaderFooter:false}); } finally { await b.close(); } })().catch(e=>{console.error(e);process.exit(1)});"""
    subprocess.run(["node", "-e", script, str(html_path), str(pdf_path)], cwd=ROOT / "frontend", check=True)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="forgesight-docs-") as temp:
        temp_path = Path(temp)
        generated: list[Path] = []
        for name, sources in DOCUMENTS.items():
            html_path = temp_path / f"{name}.html"
            staged_pdf = temp_path / f"{name}.pdf"
            html_path.write_text(make_html(name, sources), encoding="utf-8")
            export_pdf(html_path, staged_pdf)
            content = staged_pdf.read_bytes()
            if not content.startswith(b"%PDF-") or len(content) < 1500:
                raise RuntimeError(f"PDF validation failed for {name}")
            generated.append(staged_pdf)
        for staged in generated:
            (OUT / staged.name).write_bytes(staged.read_bytes())
    keep = {f"{name}.pdf" for name in DOCUMENTS}
    for old in OUT.iterdir():
        if old.is_file() and old.suffix.lower() in {".pdf", ".html"} and old.name not in keep:
            old.unlink()
    actual = {item.name for item in OUT.glob("*.pdf")}
    if actual != keep:
        raise RuntimeError(f"Expected exactly seven consolidated PDFs, got: {sorted(actual)}")
    print("Generated and validated seven consolidated PDFs:")
    for name in sorted(keep):
        path = OUT / name
        print(f"  {path.relative_to(ROOT)} ({path.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
