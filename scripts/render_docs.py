"""Build the eight consolidated, print-ready ForgeSight AI PDF deliverables."""

from __future__ import annotations

import re
import subprocess
import tempfile
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONSOLIDATED_DIR = ROOT / "docs" / "consolidated"
OUT = ROOT / "docs" / "pdf"

DOCUMENTS: dict[str, tuple[str, str, str]] = {
    "ForgeSight_01_Business_Requirements_Document": (
        "01_Complete_Business_Requirements_Document.md",
        "FS-DOC-01",
        "Complete Business Requirements Document (BRD)",
    ),
    "ForgeSight_02_User_Stories_and_Acceptance_Criteria": (
        "02_User_Stories_and_Acceptance_Criteria.md",
        "FS-DOC-02",
        "User Stories and Acceptance Criteria",
    ),
    "ForgeSight_03_Frontend_Development_Specification": (
        "03_Frontend_Development_Specification.md",
        "FS-DOC-03",
        "Frontend Development and Technical Specification",
    ),
    "ForgeSight_04_Backend_Development_Specification": (
        "04_Backend_Development_Specification.md",
        "FS-DOC-04",
        "Backend Development and Technical Specification",
    ),
    "ForgeSight_05_Overall_Technology_Stack": (
        "05_Overall_Technology_Stack.md",
        "FS-DOC-05",
        "Overall Technology Stack",
    ),
    "ForgeSight_06_System_Architecture_and_Design": (
        "06_System_Architecture_and_Design.md",
        "FS-DOC-06",
        "System Architecture and Design",
    ),
    "ForgeSight_07_Testing_and_QA_Strategy": (
        "07_Testing_and_QA_Strategy.md",
        "FS-DOC-07",
        "Testing and Quality Assurance Strategy",
    ),
    "ForgeSight_08_User_Guide_and_Project_Explanation": (
        "08_Complete_User_Guide_and_Project_Explanation.md",
        "FS-DOC-08",
        "Complete ForgeSight AI User Guide and Project Explanation",
    ),
}


def inline(text: str) -> str:
    tokens: list[str] = []

    def stash_code(match: re.Match[str]) -> str:
        idx = len(tokens)
        tokens.append(f"<code>{escape(match.group(1))}</code>")
        return f"\x00CODE{idx}\x00"

    protected = re.sub(r"`([^`]+)`", stash_code, text)
    escaped = escape(protected)
    escaped = re.sub(
        r"\[([^\]]+)\]\(([^)]+)\)",
        lambda m: f'<a href="{escape(m.group(2), quote=True)}">{m.group(1)}</a>',
        escaped,
    )
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", escaped)
    for idx, code_html in enumerate(tokens):
        escaped = escaped.replace(f"\x00CODE{idx}\x00", code_html)
    return escaped


def split_table_row(row: str) -> list[str]:
    trimmed = row.strip().removeprefix("|").removesuffix("|")
    return [cell.strip() for cell in re.split(r"(?<!\\)\|", trimmed)]


def render_svg_figure(caption: str, rel_path: str, base_dir: Path) -> str:
    svg_path = (base_dir / rel_path).resolve()
    if not svg_path.is_relative_to(ROOT.resolve()) or not svg_path.is_file():
        raise FileNotFoundError(f"Missing diagram asset: {rel_path}")
    svg_markup = svg_path.read_text(encoding="utf-8")
    svg_markup = re.sub(r"<\?xml[^>]*\?>", "", svg_markup).strip()
    return (
        '<figure class="diagram-figure">'
        f'<div class="diagram-canvas">{svg_markup}</div>'
        f"<figcaption>{inline(caption)}</figcaption>"
        "</figure>"
    )


def render_markdown(md: str, base_dir: Path) -> tuple[str, list[tuple[int, str, str]]]:
    lines = md.splitlines()
    out: list[str] = []
    toc_entries: list[tuple[int, str, str]] = []
    slug_counts: dict[str, int] = {}
    i = 0
    first_h1_skipped = False

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if not stripped or stripped == "---":
            i += 1
            continue

        # Image / SVG diagram block
        img_match = re.fullmatch(r"!\[([^\]]*)\]\(([^)]+)\)", stripped)
        if img_match:
            out.append(render_svg_figure(img_match.group(1), img_match.group(2), base_dir))
            i += 1
            continue

        # Fenced code block
        if line.startswith("```"):
            lang = line[3:].strip()
            code: list[str] = []
            i += 1
            while i < len(lines) and not lines[i].startswith("```"):
                code.append(lines[i])
                i += 1
            label = lang.upper() if lang else "CODE"
            out.append(
                '<div class="code-block">'
                f'<div class="code-lang">{escape(label)}</div>'
                f'<pre><code>{escape(chr(10).join(code))}</code></pre>'
                "</div>"
            )
            i += 1
            continue

        # Markdown table
        if (
            line.startswith("|")
            and i + 1 < len(lines)
            and re.match(r"^\s*\|?\s*:?-{2,}", lines[i + 1])
        ):
            header_cells = split_table_row(line)
            i += 2
            body_rows: list[list[str]] = []
            while i < len(lines) and lines[i].startswith("|"):
                body_rows.append(split_table_row(lines[i]))
                i += 1
            if not out and header_cells and header_cells[0] == "Document Control":
                continue
            out.append(
                "<table><thead><tr>"
                + "".join(f"<th>{inline(cell)}</th>" for cell in header_cells)
                + "</tr></thead><tbody>"
            )
            for cells in body_rows:
                padded = cells + [""] * max(0, len(header_cells) - len(cells))
                out.append(
                    "<tr>"
                    + "".join(f"<td>{inline(cell)}</td>" for cell in padded[: len(header_cells)])
                    + "</tr>"
                )
            out.append("</tbody></table>")
            continue

        # Headings
        heading = re.match(r"^(#{1,4})\s+(.*)$", line)
        if heading:
            level = len(heading.group(1))
            title = heading.group(2).strip()
            if level == 1 and not first_h1_skipped:
                first_h1_skipped = True
                i += 1
                continue
            base_slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-") or "section"
            count = slug_counts.get(base_slug, 0) + 1
            slug_counts[base_slug] = count
            slug = base_slug if count == 1 else f"{base_slug}-{count}"
            if level in {2, 3}:
                toc_entries.append((level, title, slug))
            out.append(f'<h{level} id="{escape(slug)}">{inline(title)}</h{level}>')
            i += 1
            continue

        # Multi-line blockquote / callout
        if line.startswith("> "):
            quote_lines: list[str] = []
            while i < len(lines) and lines[i].startswith("> "):
                quote_lines.append(lines[i][2:].strip())
                i += 1
            out.append(f"<blockquote>{inline(' '.join(quote_lines))}</blockquote>")
            continue

        # Unordered list
        if re.match(r"^\s*[-*] ", line):
            items: list[str] = []
            while i < len(lines) and re.match(r"^\s*[-*] ", lines[i]):
                item_text = re.sub(r"^\s*[-*] ", "", lines[i]).strip()
                i += 1
                while (
                    i < len(lines)
                    and lines[i].strip()
                    and not re.match(r"^\s*([-*] |\d+\. |#|\||```|> )", lines[i])
                    and lines[i].startswith("  ")
                ):
                    item_text += " " + lines[i].strip()
                    i += 1
                items.append(f"<li>{inline(item_text)}</li>")
            out.append("<ul>" + "".join(items) + "</ul>")
            continue

        # Ordered list
        if re.match(r"^\s*\d+\. ", line):
            items = []
            while i < len(lines) and re.match(r"^\s*\d+\. ", lines[i]):
                item_text = re.sub(r"^\s*\d+\. ", "", lines[i]).strip()
                i += 1
                while (
                    i < len(lines)
                    and lines[i].strip()
                    and not re.match(r"^\s*([-*] |\d+\. |#|\||```|> )", lines[i])
                    and lines[i].startswith("  ")
                ):
                    item_text += " " + lines[i].strip()
                    i += 1
                items.append(f"<li>{inline(item_text)}</li>")
            out.append("<ol>" + "".join(items) + "</ol>")
            continue

        # Paragraph
        paragraph = [stripped]
        i += 1
        while (
            i < len(lines)
            and lines[i].strip()
            and lines[i].strip() != "---"
            and not lines[i].startswith(("#", "|", "```", "> ", "!["))
            and not re.match(r"^\s*(?:[-*] |\d+\. )", lines[i])
        ):
            paragraph.append(lines[i].strip())
            i += 1
        out.append(f"<p>{inline(' '.join(paragraph))}</p>")

    return "\n".join(out), toc_entries


def build_html(doc_id: str, title: str, source_file: str) -> str:
    path = (CONSOLIDATED_DIR / source_file).resolve()
    if not path.is_relative_to(ROOT.resolve()) or not path.is_file():
        raise FileNotFoundError(f"Consolidated markdown source missing: {path}")

    source = path.read_text(encoding="utf-8")
    content_html, toc_entries = render_markdown(source, path.parent)

    toc_rows = []
    for level, heading_title, slug in toc_entries:
        cls = "toc-h2" if level == 2 else "toc-h3"
        toc_rows.append(
            f'<li class="{cls}"><a href="#{escape(slug)}">{inline(heading_title)}</a></li>'
        )
    toc_html = (
        '<section class="toc-page">'
        "<h2>Table of Contents</h2>"
        '<ul class="toc-list">' + "".join(toc_rows) + "</ul>"
        "</section>"
    )

    cover_html = f"""
    <header class="cover">
      <div class="cover-top">
        <span class="brand">FORGESIGHT AI</span>
        <span class="doc-id">{escape(doc_id)}</span>
      </div>
      <div class="cover-main">
        <p class="cover-kicker">CONTROLLED ENGINEERING DOCUMENTATION</p>
        <h1>{escape(title)}</h1>
        <p class="cover-sub">Industrial Visual &amp; Process Quality Intelligence Platform — Consolidated Local-Development Baseline</p>
      </div>
      <table class="cover-meta">
        <tbody>
          <tr><th>Document ID</th><td>{escape(doc_id)}</td><th>Version</th><td>1.0 (Consolidated Baseline)</td></tr>
          <tr><th>Status</th><td>Audited &amp; Consolidated — Pending Approval</td><th>Date</th><td>2026-12-11</td></tr>
          <tr><th>Scope Policy</th><td colspan="3">Local Development Only — Cloud &amp; Production Deployment Explicitly Out of Scope</td></tr>
        </tbody>
      </table>
    </header>
    """

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{escape(doc_id)} — {escape(title)}</title>
<style>
  @page {{
    size: A4;
    margin: 20mm 17mm 21mm;
    @top-left {{
      content: "ForgeSight AI · {escape(doc_id)}";
      color: #5c7076;
      font: 8pt 'Segoe UI', Arial, sans-serif;
    }}
    @top-right {{
      content: "Local Development Baseline";
      color: #5c7076;
      font: 8pt 'Segoe UI', Arial, sans-serif;
    }}
    @bottom-left {{
      content: "Confidential · Evidence-Based Engineering Documentation";
      color: #5c7076;
      font: 8pt 'Segoe UI', Arial, sans-serif;
    }}
    @bottom-right {{
      content: "Page " counter(page) " of " counter(pages);
      color: #5c7076;
      font: 8pt 'Segoe UI', Arial, sans-serif;
    }}
  }}
  @page :first {{
    @top-left {{ content: none; }}
    @top-right {{ content: none; }}
    @bottom-left {{ content: none; }}
    @bottom-right {{ content: none; }}
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    font: 10.6pt/1.52 'Segoe UI', Arial, sans-serif;
    color: #1f3036;
    text-align: left;
  }}
  .cover {{
    min-height: 245mm;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    padding: 16mm 14mm;
    border-top: 8pt solid #1c5c67;
    background: linear-gradient(180deg, #f7fbfa 0%, #ffffff 42%);
    break-after: page;
  }}
  .cover-top {{
    display: flex;
    justify-content: space-between;
    align-items: center;
  }}
  .brand {{
    font-size: 12pt;
    letter-spacing: 2.2pt;
    font-weight: 700;
    color: #287a70;
  }}
  .doc-id {{
    font: 700 10pt Consolas, monospace;
    color: #12394a;
    background: #e5f1ee;
    padding: 4pt 9pt;
    border-radius: 4pt;
  }}
  .cover-main {{
    margin: 24mm 0;
  }}
  .cover-kicker {{
    font-size: 9pt;
    letter-spacing: 1.5pt;
    font-weight: 700;
    color: #287a70;
    margin: 0 0 10pt;
  }}
  .cover h1 {{
    font-size: 26pt;
    line-height: 1.18;
    color: #102b35;
    margin: 0 0 12pt;
    border: 0;
    padding: 0;
  }}
  .cover-sub {{
    font-size: 11.5pt;
    line-height: 1.5;
    color: #4b6168;
    margin: 0;
  }}
  .cover-meta {{
    width: 100%;
    border-collapse: collapse;
    font-size: 9pt;
  }}
  .cover-meta th, .cover-meta td {{
    border: 0.6pt solid #c4d4d7;
    padding: 6pt 8pt;
    text-align: left;
  }}
  .cover-meta th {{
    background: #102b35;
    color: #ffffff;
    width: 18%;
  }}
  .cover-meta td {{
    background: #ffffff;
    color: #1f3036;
  }}
  .toc-page {{
    break-after: page;
  }}
  .toc-page h2 {{
    margin-top: 0;
    font-size: 16pt;
    border-bottom: 1.8pt solid #287a70;
    padding-bottom: 6pt;
  }}
  .toc-list {{
    list-style: none;
    padding: 0;
    margin: 12pt 0 0;
  }}
  .toc-list li {{
    margin: 4pt 0;
    line-height: 1.45;
  }}
  .toc-h2 {{
    font-weight: 700;
    font-size: 10.5pt;
    margin-top: 7pt !important;
  }}
  .toc-h3 {{
    padding-left: 14pt;
    font-size: 9.8pt;
    color: #455b61;
  }}
  .toc-list a {{
    color: #12394a;
    text-decoration: none;
  }}
  .doc-body h2 {{
    font-size: 14.5pt;
    color: #102b35;
    border-bottom: 1.5pt solid #3c9182;
    padding-bottom: 4pt;
    margin: 20pt 0 9pt;
    break-after: avoid;
  }}
  .doc-body h3 {{
    font-size: 11.8pt;
    color: #1c5c67;
    margin: 15pt 0 6pt;
    break-after: avoid;
  }}
  .doc-body h4 {{
    font-size: 10.8pt;
    color: #287a70;
    margin: 11pt 0 4pt;
    break-after: avoid;
  }}
  p {{
    margin: 5pt 0 8pt;
    orphans: 3;
    widows: 3;
  }}
  ul, ol {{
    padding-left: 18pt;
    margin: 4pt 0 9pt;
  }}
  li {{
    margin: 3pt 0;
  }}
  table {{
    border-collapse: collapse;
    width: 100%;
    margin: 9pt 0 13pt;
    font-size: 8.6pt;
    line-height: 1.38;
    table-layout: auto;
  }}
  thead {{
    display: table-header-group;
  }}
  tr {{
    break-inside: avoid;
  }}
  th {{
    background: #102b35;
    color: #ffffff;
    text-align: left;
    font-weight: 600;
  }}
  th, td {{
    border: 0.5pt solid #bfd0d4;
    padding: 5pt 6pt;
    vertical-align: top;
    overflow-wrap: break-word;
  }}
  td code {{
    overflow-wrap: anywhere;
  }}
  tbody tr:nth-child(even) td {{
    background: #f4f8f8;
  }}
  code {{
    font: 8.8pt Consolas, monospace;
    background: #eef3f3;
    padding: 1pt 3pt;
    border-radius: 2.5pt;
    color: #12394a;
  }}
  .code-block {{
    border: 0.8pt solid #c8d8d7;
    border-left: 3.5pt solid #1c5c67;
    background: #f6f9f9;
    margin: 9pt 0 12pt;
    border-radius: 3pt;
    break-inside: avoid;
  }}
  .code-lang {{
    font: 700 7.5pt 'Segoe UI', Arial, sans-serif;
    color: #287a70;
    padding: 4pt 8pt 0;
    letter-spacing: 0.6pt;
  }}
  .code-block pre {{
    margin: 0;
    padding: 5pt 8pt 8pt;
    font: 8.2pt/1.4 Consolas, monospace;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
  }}
  .code-block pre code {{
    background: transparent;
    padding: 0;
  }}
  .diagram-figure {{
    margin: 12pt 0 14pt;
    padding: 8pt;
    border: 0.8pt solid #c9d9db;
    border-radius: 4pt;
    background: #ffffff;
    text-align: center;
    break-inside: avoid;
  }}
  .diagram-canvas svg {{
    width: 100%;
    height: auto;
    max-height: 185mm;
    display: block;
    margin: 0 auto;
  }}
  .diagram-figure figcaption {{
    margin-top: 6pt;
    font-size: 9pt;
    font-weight: 600;
    color: #365057;
  }}
  blockquote {{
    margin: 9pt 0;
    padding: 7pt 10pt;
    border-left: 3.5pt solid #287a70;
    background: #f2f8f6;
    color: #274247;
    font-size: 9.8pt;
    break-inside: avoid;
  }}
  a {{
    color: #176b87;
    text-decoration: none;
  }}
</style>
</head>
<body>
  {cover_html}
  {toc_html}
  <main class="doc-body">
    {content_html}
  </main>
</body>
</html>"""


def export_pdf(html_path: Path, pdf_path: Path) -> None:
    script = (
        "const { chromium } = require('playwright'); "
        "(async()=>{ const b=await chromium.launch({headless:true}); try { "
        "const p=await b.newPage(); "
        "await p.goto('file:///'+process.argv[1].replaceAll('\\\\','/'),{waitUntil:'load'}); "
        "await p.pdf({path:process.argv[2],format:'A4',printBackground:true,preferCSSPageSize:true,displayHeaderFooter:false}); "
        "} finally { await b.close(); } })().catch(e=>{console.error(e);process.exit(1)});"
    )
    subprocess.run(
        ["node", "-e", script, str(html_path), str(pdf_path)],
        cwd=ROOT / "frontend",
        check=True,
    )


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="forgesight-docs-") as temp:
        temp_path = Path(temp)
        generated: list[Path] = []
        for name, (source_file, doc_id, title) in DOCUMENTS.items():
            html_path = temp_path / f"{name}.html"
            staged_pdf = temp_path / f"{name}.pdf"
            html_path.write_text(build_html(doc_id, title, source_file), encoding="utf-8")
            export_pdf(html_path, staged_pdf)
            content = staged_pdf.read_bytes()
            if not content.startswith(b"%PDF-") or len(content) < 5000:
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
        raise RuntimeError(f"Expected eight consolidated PDFs, got: {sorted(actual)}")

    print("Generated and validated eight consolidated PDFs:")
    for name in sorted(keep):
        path = OUT / name
        print(f"  {path.relative_to(ROOT)} ({path.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
