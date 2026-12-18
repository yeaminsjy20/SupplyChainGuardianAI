import io
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas


def generate_waiver_and_carbon_pdf(
    po_number: str,
    buyer_code: str,
    subject: str,
    body: str,
    co2e_avoided_tonnes: float,
    audit_hash: str,
) -> bytes:
    """
    Security S8: Programmatic ReportLab PDF generation (zero HTML/JS parsing).
    Produces a clean Buyer Mill-Waiver & EU DPP Scope 3 Carbon Avoidance Certificate.
    """
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4

    # Header bar
    c.setFillColorRGB(0.043, 0.082, 0.188)
    c.rect(0, h - 28 * mm, w, 28 * mm, fill=1, stroke=0)
    c.setFillColorRGB(1, 1, 1)
    c.setFont("Helvetica-Bold", 15)
    c.drawString(18 * mm, h - 14 * mm, "SupplyChain Guardian AI — Mill-Waiver & Carbon Certificate")
    c.setFont("Helvetica", 9.5)
    c.drawString(18 * mm, h - 21 * mm, f"Gazipur Knit Ltd. | {po_number} | {buyer_code} | Audit Hash #{audit_hash}")

    y = h - 42 * mm
    c.setFillColorRGB(0.08, 0.12, 0.2)
    c.setFont("Helvetica-Bold", 11.5)
    c.drawString(18 * mm, y, "Subject:")
    c.setFont("Helvetica", 10.5)
    c.drawString(38 * mm, y, subject[:85])

    y -= 12 * mm
    c.setFont("Helvetica-Bold", 11)
    c.drawString(18 * mm, y, "Formal Waiver Notice (Master Supply Agreement §4.1)")
    y -= 7 * mm
    c.setFont("Helvetica", 9.5)
    for raw_line in body.splitlines():
        line = raw_line.strip()
        if not line:
            y -= 4 * mm
            continue
        while len(line) > 95:
            c.drawString(18 * mm, y, line[:95])
            line = line[95:]
            y -= 5 * mm
        c.drawString(18 * mm, y, line)
        y -= 5.5 * mm

    # EU DPP Scope 3 Carbon Avoidance Box
    y -= 8 * mm
    c.setStrokeColorRGB(0.078, 0.722, 0.651)
    c.setFillColorRGB(0.94, 0.99, 0.98)
    c.roundRect(18 * mm, y - 28 * mm, w - 36 * mm, 28 * mm, 4 * mm, fill=1, stroke=1)
    c.setFillColorRGB(0.043, 0.082, 0.188)
    c.setFont("Helvetica-Bold", 11)
    c.drawString(24 * mm, y - 9 * mm, "UN SDG 9.4 / EU DPP Scope 3 Air-Freight Avoidance Proof")
    c.setFont("Helvetica", 9.5)
    c.drawString(
        24 * mm,
        y - 16 * mm,
        f"Estimated CO2e Avoided: {co2e_avoided_tonnes:.2f} tCO2e (Ocean vs Air, GLEC v3.2 / DEFRA 602 - 14 g/t-km)",
    )
    c.drawString(24 * mm, y - 23 * mm, f"Tamper-Evident Audit Chain Reference: #{audit_hash}")

    c.showPage()
    c.save()
    return buf.getvalue()
