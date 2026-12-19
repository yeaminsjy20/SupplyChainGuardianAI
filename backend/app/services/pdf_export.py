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
    status_label: str = "Pending",
    co2e_tonnes: float = 2.5,
    co2e_km: float = 7500.0,
    co2e_exact_tonnes: float | None = None,
    decided_at: str | None = None,
) -> bytes:
    """
    Security S8: Programmatic ReportLab PDF generation (zero HTML/JS parsing).
    Produces a Buyer Mill-Waiver & UN SDG 9.4 Estimated Avoided Emissions Record.
    Header clearly states DRAFT until status is Approved.
    """
    is_approved = status_label == "Approved"
    exact_val = co2e_exact_tonnes if co2e_exact_tonnes is not None else round(co2e_tonnes * co2e_km * (602.0 - 14.0) / 1_000_000.0, 4)
    header_tag = "APPROVED — SIGNED RECORD" if is_approved else f"DRAFT ({status_label.upper()}) — NOT FINAL"
    decision_ts = decided_at or "Pending final decision"

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4

    # Header bar
    c.setFillColorRGB(0.043, 0.082, 0.188)
    c.rect(0, h - 32 * mm, w, 32 * mm, fill=1, stroke=0)
    c.setFillColorRGB(1, 1, 1)
    c.setFont("Helvetica-Bold", 14)
    c.drawString(18 * mm, h - 12 * mm, f"SupplyChain Guardian AI — {header_tag}")
    c.setFont("Helvetica", 9.0)
    c.drawString(18 * mm, h - 19 * mm, f"Gazipur Knit Ltd. | {po_number} | {buyer_code} | Decision Time: {decision_ts}")
    c.setFont("Helvetica", 7.8)
    c.drawString(18 * mm, h - 26 * mm, f"SHA-256 Audit Hash: {audit_hash}")

    y = h - 44 * mm
    c.setFillColorRGB(0.08, 0.12, 0.2)
    c.setFont("Helvetica-Bold", 11)
    c.drawString(18 * mm, y, "Subject:")
    c.setFont("Helvetica", 10)
    c.drawString(38 * mm, y, subject[:90])

    y -= 11 * mm
    c.setFont("Helvetica-Bold", 10.5)
    c.drawString(18 * mm, y, "Formal Waiver / Action Notice (Master Supply Agreement §4.1)")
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

    # UN SDG 9.4 Estimated Avoided Emissions Box (explicitly labeled estimate, not certificate)
    y -= 8 * mm
    c.setStrokeColorRGB(0.078, 0.722, 0.651)
    c.setFillColorRGB(0.94, 0.99, 0.98)
    c.roundRect(18 * mm, y - 34 * mm, w - 36 * mm, 34 * mm, 4 * mm, fill=1, stroke=1)
    c.setFillColorRGB(0.043, 0.082, 0.188)
    c.setFont("Helvetica-Bold", 10.5)
    c.drawString(24 * mm, y - 9 * mm, "UN SDG 9.4 — Estimated Avoided Emissions (Scope 3 Air vs Ocean)")
    c.setFont("Helvetica", 9.0)
    c.drawString(
        24 * mm,
        y - 16 * mm,
        f"Formula Inputs: {co2e_tonnes:.2f} tonnes x {co2e_km:.0f} km x (602 - 14) g/t-km / 1,000,000",
    )
    c.drawString(
        24 * mm,
        y - 22.5 * mm,
        f"Estimated Avoided Emissions: {exact_val:.3f} tCO2e (display rounded: {co2e_avoided_tonnes:.2f} tCO2e)",
    )
    c.setFont("Helvetica", 7.8)
    c.drawString(24 * mm, y - 29 * mm, f"Audit Chain Hash: {audit_hash}")

    c.showPage()
    c.save()
    return buf.getvalue()
