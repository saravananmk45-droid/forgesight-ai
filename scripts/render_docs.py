"""Convert project Markdown documents to print-oriented HTML for Edge PDF export.

This deliberately supports the Markdown subset used by the planning documents.
It does not render Mermaid syntax; diagrams remain labeled source blocks.
"""
from html import escape
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "pdf"

def inline(text: str) -> str:
    text = escape(text)
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', text)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", text)
    return text

def render(md: str) -> str:
    lines = md.splitlines()
    out = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip() or line.strip() == "---":
            i += 1; continue
        if line.startswith("```"):
            lang = line[3:].strip()
            code = []
            i += 1
            while i < len(lines) and not lines[i].startswith("```"):
                code.append(lines[i]); i += 1
            label = "Diagram source" if lang == "mermaid" else (lang or "Code")
            out.append(f'<div class="diagram"><b>{escape(label)}</b><pre>{escape(chr(10).join(code))}</pre></div>')
            i += 1; continue
        if line.startswith("|") and i + 1 < len(lines) and re.match(r"\s*\|?\s*:?-{2,}", lines[i + 1]):
            rows = [line]
            i += 2
            while i < len(lines) and lines[i].startswith("|"):
                rows.append(lines[i]); i += 1
            out.append('<table><thead><tr>' + ''.join('<th>'+inline(c.strip())+'</th>' for c in rows[0].strip('|').split('|')) + '</tr></thead><tbody>')
            for row in rows[1:]:
                out.append('<tr>' + ''.join('<td>'+inline(c.strip())+'</td>' for c in row.strip('|').split('|')) + '</tr>')
            out.append('</tbody></table>'); continue
        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if m:
            level = len(m.group(1)); out.append(f'<h{level}>{inline(m.group(2))}</h{level}>'); i += 1; continue
        if line.startswith("> "):
            out.append('<blockquote>'+inline(line[2:])+'</blockquote>'); i += 1; continue
        if re.match(r"^\s*[-*] ", line):
            items=[]
            while i < len(lines) and re.match(r"^\s*[-*] ", lines[i]):
                items.append('<li>'+inline(re.sub(r"^\s*[-*] ","",lines[i]))+'</li>'); i+=1
            out.append('<ul>'+''.join(items)+'</ul>'); continue
        if re.match(r"^\s*\d+\. ", line):
            items=[]
            while i < len(lines) and re.match(r"^\s*\d+\. ", lines[i]):
                items.append('<li>'+inline(re.sub(r"^\s*\d+\. ","",lines[i]))+'</li>'); i+=1
            out.append('<ol>'+''.join(items)+'</ol>'); continue
        para=[line.strip()]; i+=1
        while i < len(lines) and lines[i].strip() and not lines[i].startswith(("#", "|", "```", "> ")) and not re.match(r"^\s*(?:[-*] |\d+\. )",lines[i]):
            para.append(lines[i].strip()); i+=1
        out.append('<p>'+inline(' '.join(para))+'</p>')
    return '\n'.join(out)

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    sources = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]
    for source in sources:
        body = render(source.read_text(encoding="utf-8"))
        title = source.stem.replace("_", " ").replace("-", " ")
        output_stem = "Documentation_Index" if source.parent.name == "docs" and source.name == "README.md" else source.stem
        html = f'''<!doctype html><html><head><meta charset="utf-8"><title>{escape(title)}</title>
<style>
@page {{ size:A4; margin:18mm 17mm 19mm; @bottom-right {{ content:"ForgeSight AI  •  " counter(page); color:#65717d; font:8pt Arial; }} }}
body {{ font:10pt/1.42 Arial, sans-serif; color:#202b36; }} h1 {{ color:#12334b; font-size:25pt; margin:0 0 18pt; border-bottom:3px solid #2b7a78; padding-bottom:10pt; }} h2 {{ color:#184b62; font-size:16pt; margin:21pt 0 7pt; break-after:avoid; }} h3 {{ color:#245d6b; font-size:12pt; margin:15pt 0 5pt; break-after:avoid; }} h4 {{ font-size:11pt; break-after:avoid; }} p {{ margin:5pt 0 8pt; }} ul,ol {{ padding-left:20pt; margin:4pt 0 9pt; }} li {{ margin:2pt 0; }} table {{ border-collapse:collapse; width:100%; margin:9pt 0 14pt; font-size:8pt; line-height:1.28; table-layout:auto; }} thead {{ display:table-header-group; }} tr {{ break-inside:avoid; }} th {{ background:#12334b; color:white; text-align:left; }} th,td {{ border:0.5pt solid #b9c6cf; padding:5pt; vertical-align:top; overflow-wrap:anywhere; }} tr:nth-child(even) td {{ background:#f2f6f8; }} code {{ font-family:Consolas,monospace; font-size:9pt; }} .diagram {{ border-left:3px solid #2b7a78; background:#f3f7f8; padding:8pt; margin:10pt 0; break-inside:avoid; }} pre {{ font:8pt/1.3 Consolas,monospace; white-space:pre-wrap; overflow-wrap:anywhere; }} blockquote {{ border-left:2px solid #93aab7; padding-left:10pt; color:#495b66; }} a {{ color:#176b87; text-decoration:none; }}
</style></head><body>{body}</body></html>'''
        (OUT / f"{output_stem}.html").write_text(html, encoding="utf-8")
        print(f"Rendered HTML: docs/pdf/{output_stem}.html")

if __name__ == "__main__": main()
