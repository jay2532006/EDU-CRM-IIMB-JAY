"""The presenter's page with the QR code of the public page."""

import html

import segno

from . import settings


def write(public: str):
    page = settings.LOCAL / "share.html"
    page.write_text(f"""<!doctype html><html lang="en"><meta charset="utf-8"><title>EduCRM QR code</title>
<style>body{{font:18px/1.5 "Segoe UI",sans-serif;background:#faf7f1;color:#1d1c1a;display:grid;place-items:center;min-height:90vh;text-align:center}}
h1{{font-size:2rem;margin:0 0 1rem}}</style>
<main><h1>Scan to ask about admission</h1>{segno.make(public, error="l").svg_inline(scale=9, border=4, light="#fff")}<p>{html.escape(public)}</p></main></html>""", "utf-8")
    return page
