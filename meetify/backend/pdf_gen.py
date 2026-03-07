from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Tuple

from .schema import normalize_summary_payload


class PDFGenerator:
    def __init__(self, output_dir: str = "output"):
        self.output_dir = Path(__file__).resolve().parents[1] / output_dir
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.last_generation_meta: Dict[str, Any] = {}

    def _render_html(self, summary: Dict[str, Any], meeting_topic: str, meeting_date: str) -> str:
        blocks = []
        for block in summary.get("time_blocks", []):
            blocks.append(
                f"""
                <section class=\"block\">
                  <h3>[{block.get('time_block', '')}] {block.get('topic', 'Discussion')}</h3>
                  <p><strong>Action Items:</strong> {', '.join(block.get('action_items', [])) or 'None'}</p>
                  <p><strong>Decisions:</strong> {', '.join(block.get('decisions', [])) or 'None'}</p>
                  <p><strong>Risks:</strong> {', '.join(block.get('risks', [])) or 'None'}</p>
                </section>
                """
            )

        return f"""
        <html>
          <head>
            <meta charset=\"utf-8\" />
            <style>
              body {{ font-family: Helvetica, Arial, sans-serif; margin: 32px; color: #0f172a; }}
              h1 {{ color: #0f766e; margin-bottom: 8px; }}
              h2 {{ color: #155e75; margin-top: 24px; }}
              .meta {{ color: #334155; font-size: 12px; margin-bottom: 16px; }}
              .summary {{ background: #f1f5f9; border-left: 4px solid #0f766e; padding: 12px; }}
              .block {{ border-bottom: 1px solid #cbd5e1; padding: 10px 0; }}
              .list {{ margin: 0; padding-left: 20px; }}
            </style>
          </head>
          <body>
            <h1>Minutes of Meeting: {meeting_topic}</h1>
            <p class=\"meta\"><strong>Date:</strong> {meeting_date}</p>

            <div class=\"summary\">
              <h2>Summary</h2>
              <p>{summary.get('summary_text', 'No summary available')}</p>
              <h3>Action Items</h3>
              <ul class=\"list\">{''.join(f'<li>{item}</li>' for item in summary.get('action_items', []))}</ul>
              <h3>Decisions</h3>
              <ul class=\"list\">{''.join(f'<li>{item}</li>' for item in summary.get('decisions', []))}</ul>
              <h3>Risks</h3>
              <ul class=\"list\">{''.join(f'<li>{item}</li>' for item in summary.get('risks', []))}</ul>
            </div>

            <h2>Time Blocks</h2>
            {''.join(blocks)}
          </body>
        </html>
        """

    def _escape_pdf_text(self, text: str) -> str:
        return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    def _write_basic_pdf(self, lines: List[str], output_path: Path) -> None:
        content_lines = ["BT", "/F1 10 Tf", "14 TL", "72 760 Td"]
        for i, line in enumerate(lines):
            escaped = self._escape_pdf_text(line[:140])
            if i > 0:
                content_lines.append("T*")
            content_lines.append(f"({escaped}) Tj")
        content_lines.append("ET")

        stream = "\n".join(content_lines).encode("latin-1", errors="replace")

        objects: List[bytes] = []
        objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
        objects.append(b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>")
        objects.append(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>"
        )
        objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
        objects.append(b"<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n" + stream + b"\nendstream")

        header = b"%PDF-1.4\n"
        out = bytearray(header)
        offsets = [0]
        for idx, obj in enumerate(objects, start=1):
            offsets.append(len(out))
            out.extend(f"{idx} 0 obj\n".encode("ascii"))
            out.extend(obj)
            out.extend(b"\nendobj\n")

        xref_start = len(out)
        out.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
        out.extend(b"0000000000 65535 f \n")
        for off in offsets[1:]:
            out.extend(f"{off:010d} 00000 n \n".encode("ascii"))

        out.extend(
            (
                "trailer\n"
                f"<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
                "startxref\n"
                f"{xref_start}\n"
                "%%EOF\n"
            ).encode("ascii")
        )

        output_path.write_bytes(bytes(out))

    def _generate_with_weasyprint(self, html_content: str, output_path: Path) -> None:
        from weasyprint import HTML  # lazy import to avoid startup crashes on missing C-libs

        HTML(string=html_content).write_pdf(str(output_path))

    def generate_pdf(
        self,
        mom_json: Dict[str, Any],
        meeting_topic: str = "Meeting",
        meeting_date: str | None = None,
        file_name: str | None = None,
        return_meta: bool = False,
    ):
        meeting_date = meeting_date or datetime.now().strftime("%Y-%m-%d %H:%M")
        summary = normalize_summary_payload(mom_json)

        if file_name:
            output_path = self.output_dir / file_name
        else:
            safe_topic = meeting_topic.replace(" ", "_")
            output_path = self.output_dir / f"MoM_{safe_topic}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"

        meta: Dict[str, Any] = {
            "output_path": str(output_path),
            "engine": "weasyprint",
            "fallback_used": False,
            "error": None,
        }

        html_content = self._render_html(summary, meeting_topic=meeting_topic, meeting_date=meeting_date)
        try:
            self._generate_with_weasyprint(html_content, output_path)
        except Exception as exc:
            meta["engine"] = "basic_pdf_fallback"
            meta["fallback_used"] = True
            meta["error"] = str(exc)

            fallback_lines: List[str] = [
                f"Minutes of Meeting: {meeting_topic}",
                f"Date: {meeting_date}",
                "",
                "Summary:",
                summary.get("summary_text", "No summary available."),
                "",
                "Action Items:",
                *[f"- {item}" for item in summary.get("action_items", [])],
                "",
                "Decisions:",
                *[f"- {item}" for item in summary.get("decisions", [])],
                "",
                "Risks:",
                *[f"- {item}" for item in summary.get("risks", [])],
            ]
            self._write_basic_pdf(fallback_lines, output_path)

        self.last_generation_meta = meta
        print(f"Generated PDF at {output_path} using {meta['engine']}")

        if return_meta:
            return str(output_path), meta
        return str(output_path)


if __name__ == "__main__":
    generator = PDFGenerator()
    sample = {
        "summary_text": "Discussed release planning and launch readiness.",
        "action_items": ["Finalize release checklist"],
        "decisions": ["Ship beta on Monday"],
        "risks": ["Potential QA delays"],
        "time_blocks": [
            {
                "time_block": "0:00 - 5:00",
                "topic": "Launch planning",
                "action_items": ["Finalize release checklist"],
                "decisions": ["Ship beta on Monday"],
                "risks": ["Potential QA delays"],
            }
        ],
    }
    path, details = generator.generate_pdf(sample, meeting_topic="Weekly Sync", return_meta=True)
    print(path)
    print(details)
