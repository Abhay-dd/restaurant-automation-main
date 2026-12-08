"""Receipt engine: one fixed layout for every bill PDF (WhatsApp link, POS print, public bill page).

Geometry: 80 mm thermal roll, 10 mm padding on every side (60 mm printable width), one continuous page whose
height fits the content, so printers never scale or split it.
Type: Helvetica only (sans-serif, built into every PDF reader: nothing to embed, nothing to substitute).
  brand header 16 pt Bold, centred | line items 10 pt Regular on a 70 % / 30 % grid, amounts right-aligned |
  total 14 pt Bold, placed in the lower third of the page.
Colour: pure black on white (monochrome). No title bars, URLs, page numbers or dates added by a browser: the PDF
is drawn directly, never printed from a web page.
Built-in fonts have no rupee sign, so amounts read "Rs.".
"""
import io

from reportlab.lib.colors import black
from reportlab.lib.units import mm
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

from app.utils.time import IST

PAGE_W = 80 * mm
MARGIN = 10 * mm
CONTENT_W = PAGE_W - 2 * MARGIN
DESC_W = CONTENT_W * 0.70
AMOUNT_W = CONTENT_W * 0.30
REGULAR, BOLD = "Helvetica", "Helvetica-Bold"
HEADER_PT, ITEM_PT, TOTAL_PT = 16, 10, 14
LEAD = 1.3  # line height = size x LEAD
GAP = 3 * mm
RULE = "rule"


def _wrap(text: str, font: str, size: float, width: float) -> list[str]:
    lines = simpleSplit(text, font, size, width) or [""]
    out = []
    for ln in lines:  # a single unbreakable word wider than the column is cut, never allowed to overflow
        while stringWidth(ln, font, size) > width and len(ln) > 1:
            ln = ln[:-1]
        out.append(ln)
    return out


def _rows(restaurant_name: str, bill: dict) -> tuple[list, list]:
    """(top block, bottom block). Rows: (font, size, left, right|None, align) or RULE or ("gap", points)."""
    top = [(BOLD, HEADER_PT, ln, None, "center") for ln in _wrap(restaurant_name, BOLD, HEADER_PT, CONTENT_W)]
    meta = f"Bill {bill['bill_no']}" + (f"  |  Table {bill['table_label']}" if bill.get("table_label") else "")
    top += [("gap", GAP / 2), (REGULAR, ITEM_PT, meta, None, "center"),
            (REGULAR, ITEM_PT, bill["created_at"].astimezone(IST).strftime("%d %b %Y, %I:%M %p"), None, "center"),
            ("gap", GAP), RULE, ("gap", GAP)]
    for li in bill["lines"]:
        desc = _wrap(f"{li['quantity']} x {li['name']}", REGULAR, ITEM_PT, DESC_W)
        top.append((REGULAR, ITEM_PT, desc[0], f"Rs. {li['line_total']}", "left"))
        top += [(REGULAR, ITEM_PT, d, None, "left") for d in desc[1:]]
        if li.get("note"):
            top += [(REGULAR, ITEM_PT, d, None, "left")
                    for d in _wrap(f"  note: {li['note']}", REGULAR, ITEM_PT, DESC_W)]

    bottom = [("gap", GAP), RULE, ("gap", GAP), (REGULAR, ITEM_PT, "Subtotal", f"Rs. {bill['subtotal']}", "left")]
    if bill["discount"] != "0.00":
        bottom.append((REGULAR, ITEM_PT, "Discount", f"- Rs. {bill['discount']}", "left"))
    if bill.get("tax"):
        bottom.append((REGULAR, ITEM_PT, "Tax", f"Rs. {bill['tax']}", "left"))
    bottom += [("gap", GAP / 2), (BOLD, TOTAL_PT, "TOTAL", f"Rs. {bill['total']}", "left"), ("gap", GAP / 2),
               (REGULAR, ITEM_PT, f"Paid by {bill['payment_mode'].upper()}", None, "left")]
    if bill.get("voided"):
        bottom.append((BOLD, TOTAL_PT, "VOID - NOT A VALID BILL", None, "center"))
    bottom += [("gap", GAP), (REGULAR, ITEM_PT, "Thank you! Visit again.", None, "center")]
    return top, bottom


def _height(rows: list) -> float:
    h = 0.0
    for r in rows:
        if r == RULE:
            h += 0.5
        elif r[0] == "gap":
            h += r[1]
        else:
            h += r[1] * LEAD
    return h


def bill_pdf(restaurant_name: str, bill: dict) -> bytes:
    top, bottom = _rows(restaurant_name, bill)
    top_h, bottom_h = _height(top), _height(bottom)
    # Distance from the page's bottom edge to the top of the TOTAL row: it must sit in the lower third.
    total_i = next(i for i, r in enumerate(bottom) if r != RULE and r[0] == BOLD and r[2] == "TOTAL")
    total_from_bottom = MARGIN + bottom_h - _height(bottom[:total_i])
    page_h = max(2 * MARGIN + top_h + bottom_h, 3 * total_from_bottom)

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(PAGE_W, page_h), pageCompression=1)
    c.setTitle(f"Bill {bill['bill_no']}")
    c.setAuthor(restaurant_name)
    c.setFillColor(black)
    c.setStrokeColor(black)

    def draw(rows: list, y: float) -> float:
        for r in rows:
            if r == RULE:
                c.setLineWidth(0.5)
                c.setDash(2, 2)
                c.line(MARGIN, y, PAGE_W - MARGIN, y)
                c.setDash()
                y -= 0.5
                continue
            if r[0] == "gap":
                y -= r[1]
                continue
            font, size, left, right, align = r
            y -= size * LEAD
            baseline = y + (size * LEAD - size) / 2 + size * 0.2
            c.setFont(font, size)
            if align == "center":
                c.drawCentredString(PAGE_W / 2, baseline, left)
            else:
                c.drawString(MARGIN, baseline, left)
            if right is not None:
                c.drawRightString(PAGE_W - MARGIN, baseline, right)
        return y

    draw(top, page_h - MARGIN)
    draw(bottom, MARGIN + bottom_h)  # totals anchored to the bottom margin
    c.showPage()
    c.save()
    return buf.getvalue()
