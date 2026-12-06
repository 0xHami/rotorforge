"""PDF rendering of the build guide (OUT-012) with fpdf2: the guide's own HTML, a Unicode font when the system has one.

The engine renders Markdown and HTML; the PDF is the API's job so the engine keeps no document dependency. DejaVu Sans
(Debian/Ubuntu `fonts-dejavu-core`) carries the symbols the guide uses (≥, ±, ·, Ω, →); without it the core Helvetica
font is used and those characters are replaced by ASCII equivalents, and the PDF says so in its footer.
"""
from __future__ import annotations

import re
from pathlib import Path

from rotorforge_engine.outputs import guide_html

FONT_CANDIDATES = [Path("/usr/share/fonts/truetype/dejavu"), Path("/usr/share/fonts/dejavu"), Path("/usr/share/fonts/TTF")]
_ASCII = {"≥": ">=", "≤": "<=", "±": "+/-", "·": "-", "Ω": "ohm", "→": "->", "—": "-", "–": "-", "×": "x", "≈": "~", "°": " deg", "’": "'", "“": '"', "”": '"'}


def _font_dir() -> Path | None:
    for d in FONT_CANDIDATES:
        if (d / "DejaVuSans.ttf").exists() and (d / "DejaVuSans-Bold.ttf").exists():
            return d
    return None


def _body(html_doc: str) -> str:
    """The guide's text: the document's body without its masthead (the logo is SVG, which this renderer does not draw)."""
    m = re.search(r"<body>(.*)</body>", html_doc, re.DOTALL)
    body = m.group(1) if m else html_doc
    return re.sub(r'<header class="brand">.*?</header>', "", body, count=1, flags=re.DOTALL)


def guide_pdf(markdown_text: str, title: str = "Rotorforge build guide") -> bytes:
    """The guide as PDF bytes. Assumes fpdf2 is installed (the `api` extra)."""
    try:
        from fpdf import FPDF
    except ImportError as e:  # pragma: no cover
        raise RuntimeError("pip install fpdf2 (the 'api' extra) for PDF guides") from e
    body = _body(guide_html(markdown_text, title))
    pdf = FPDF(orientation="P", unit="mm", format="A4")
    pdf.set_margins(14, 14, 14)
    pdf.set_auto_page_break(auto=True, margin=16)
    fonts = _font_dir()
    if fonts is not None:
        pdf.add_font("DejaVu", "", str(fonts / "DejaVuSans.ttf"))
        pdf.add_font("DejaVu", "B", str(fonts / "DejaVuSans-Bold.ttf"))
        family, note = "DejaVu", None
    else:
        family, note = "helvetica", "rendered with the core Helvetica font: ≥ ± Ω → were replaced by ASCII equivalents"
        for k, v in _ASCII.items():
            body = body.replace(k, v)
        body = body.encode("latin-1", "replace").decode("latin-1")
    pdf.set_title(title)
    pdf.set_font(family, size=9)
    pdf.add_page()
    pdf.write_html(body, font_family=family, tag_styles=None)
    if note:
        pdf.ln(4)
        pdf.set_font(family, size=7)
        pdf.write(4, note)
    return bytes(pdf.output())
