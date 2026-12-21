"""Generate presentation-ready PNG + PDF demo challans using Chrome headless (perfect Bangla HarfBuzz shaping) and PyMuPDF rasterization."""
from pathlib import Path
import html
import shutil
import subprocess
import tempfile
import pymupdf

OUT_DIR = Path.home() / "Desktop" / "SupplyChainGuardian_Demo_Challans"
REPO_ROOT = Path(__file__).resolve().parents[2]
NOTO_BENGALI_CSS = REPO_ROOT / "node_modules" / "@fontsource" / "noto-sans-bengali" / "index.css"

CHROME_CANDIDATES = (
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
)

CHALLANS = [
    {
        "stem": "01_Bangla_Simulated_Challan_PO409_Pass",
        "eyebrow": "SIMULATED SCANNED PAPER CHALLAN",
        "supplier": "সাপ্লায়ার বি (গাজীপুর স্পিনিং)",
        "challan_no": "CH-2026-0842",
        "date_label": "তারিখ (Date)",
        "date_val": "০৪/১২/২০২৬",
        "po_label": "রেফারেন্স (PO Ref)",
        "po_val": "PO #409",
        "item_label": "মালামালের বিবরণ (Item)",
        "item_val": "কম্বড কটন সুতা (৩০এস · ১৮০ জিএসএম)",
        "qty_label": "পরিমাণ (Quantity)",
        "qty_val": "১২০০ কেজি",
        "price_label": "একক দর (Unit Price)",
        "price_val": "$৩.২০",
        "total_label": "মোট মূল্য (Handwritten Total)",
        "total_val": "$৩,৮৪০.০০",
        "is_pass": True,
        "footer_left": "Bangla Numeral Normalization:",
        "footer_right": "১২০০ → 1200",
    },
    {
        "stem": "02_Bangla_Simulated_Challan_PO409_Mismatch",
        "eyebrow": "SIMULATED SCANNED PAPER CHALLAN",
        "supplier": "মিল সি (সাভার ইপিজেড)",
        "challan_no": "CH-2026-0849",
        "date_label": "তারিখ (Date)",
        "date_val": "০৪/১২/২০২৬",
        "po_label": "রেফারেন্স (PO Ref)",
        "po_val": "PO #409",
        "item_label": "মালামালের বিবরণ (Item)",
        "item_val": "কম্বড কটন সুতা (৩০এস ব্যাকআপ)",
        "qty_label": "পরিমাণ (Quantity)",
        "qty_val": "৮৫০ কেজি",
        "price_label": "একক দর (Unit Price)",
        "price_val": "$৩.৪৫",
        "total_label": "মোট মূল্য (Handwritten Total)",
        "total_val": "$৩,১৮০.০০",
        "is_pass": False,
        "footer_left": "Bangla Numeral Normalization:",
        "footer_right": "৮৫০ → 850",
    },
    {
        "stem": "03_English_Challan_PO409_Pass",
        "eyebrow": "DELIVERY CHALLAN",
        "supplier": "Supplier B (Gazipur Spinning)",
        "challan_no": "CH-2026-0409-A",
        "date_label": "Date",
        "date_val": "04/12/2026",
        "po_label": "PO Reference",
        "po_val": "PO #409",
        "item_label": "Material Description",
        "item_val": "Combed Cotton Yarn (30s · 180 GSM)",
        "qty_label": "Quantity (kg)",
        "qty_val": "1200",
        "price_label": "Unit Price ($)",
        "price_val": "3.20",
        "total_label": "Total ($)",
        "total_val": "3840.00",
        "is_pass": True,
        "footer_left": "Authorized Delivery Slip",
        "footer_right": "1200 x $3.20 = $3,840.00",
    },
    {
        "stem": "04_English_Challan_PO409_Mismatch",
        "eyebrow": "DELIVERY CHALLAN",
        "supplier": "Mill C (Savar EPZ)",
        "challan_no": "CH-2026-0409-B",
        "date_label": "Date",
        "date_val": "04/12/2026",
        "po_label": "PO Reference",
        "po_val": "PO #409",
        "item_label": "Material Description",
        "item_val": "Combed Cotton Yarn (30s Backup)",
        "qty_label": "Quantity (kg)",
        "qty_val": "850",
        "price_label": "Unit Price ($)",
        "price_val": "3.45",
        "total_label": "Total ($)",
        "total_val": "3180.00",
        "is_pass": False,
        "footer_left": "Authorized Delivery Slip",
        "footer_right": "Mismatch: expected $2,932.50",
    },
    {
        "stem": "05_Bangla_Trim_Challan_PO412_Pass",
        "eyebrow": "SIMULATED SCANNED PAPER CHALLAN",
        "supplier": "ডাইং হাউস ডি (আশুলিয়া)",
        "challan_no": "CH-2026-0855",
        "date_label": "তারিখ (Date)",
        "date_val": "০৩/১২/২০২৬",
        "po_label": "রেফারেন্স (PO Ref)",
        "po_val": "PO #412",
        "item_label": "মালামালের বিবরণ (Item)",
        "item_val": "রিব কলার ট্রিম (নেভি ব্লু)",
        "qty_label": "পরিমাণ (Quantity)",
        "qty_val": "৫০০০ পিস",
        "price_label": "একক দর (Unit Price)",
        "price_val": "$০.১৪",
        "total_label": "মোট মূল্য (Handwritten Total)",
        "total_val": "$৭০০.০০",
        "is_pass": True,
        "footer_left": "Bangla Numeral Normalization:",
        "footer_right": "৫০০০ → 5000",
    },
]


def find_browser() -> str:
    for cand in CHROME_CANDIDATES:
        if Path(cand).is_file():
            return cand
    found = shutil.which("chrome") or shutil.which("msedge")
    if found:
        return found
    raise FileNotFoundError("Neither Chrome nor Edge found for headless Bangla PDF rendering.")


def build_html(item: dict) -> str:
    total_bg = "#ecfdf5" if item["is_pass"] else "#fef2f2"
    total_fg = "#166534" if item["is_pass"] else "#991b1b"
    font_link = f'<link rel="stylesheet" href="{NOTO_BENGALI_CSS.as_uri()}">' if NOTO_BENGALI_CSS.is_file() else ""
    e = html.escape
    return f"""<!DOCTYPE html>
<html lang="bn">
<head>
<meta charset="UTF-8">
{font_link}
<style>
  @page {{
    size: 860px 540px;
    margin: 0;
  }}
  * {{
    box-sizing: border-box;
    margin: 0;
    padding: 0;
  }}
  body {{
    width: 860px;
    height: 540px;
    padding: 28px;
    background: #ffffff;
    font-family: 'Noto Sans Bengali', 'Nirmala UI', 'Kalpurush', 'Segoe UI', sans-serif;
    color: #0f172a;
    -webkit-print-color-adjust: exact;
    print-color-adjust: exact;
  }}
  .card {{
    width: 100%;
    height: 100%;
    background: #FFFDF7;
    border: 2px solid #FCD34D;
    border-radius: 18px;
    padding: 28px 32px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
  }}
  .header {{
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    border-bottom: 1.5px solid #FDE68A;
    padding-bottom: 16px;
  }}
  .eyebrow {{
    font-size: 13px;
    font-weight: 700;
    letter-spacing: 0.08em;
    color: #92400e;
    text-transform: uppercase;
  }}
  .supplier {{
    font-size: 24px;
    font-weight: 700;
    color: #0f172a;
    margin-top: 6px;
  }}
  .badge {{
    background: #f1f5f9;
    border: 1px solid #cbd5e1;
    color: #334155;
    padding: 6px 14px;
    border-radius: 999px;
    font-size: 14px;
    font-weight: 600;
    white-space: nowrap;
  }}
  .meta-box {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 16px;
    background: #ffffff;
    border: 1.5px solid #FDE68A;
    border-radius: 12px;
    padding: 14px 20px;
  }}
  .meta-label {{
    font-size: 13px;
    color: #64748b;
    display: block;
    margin-bottom: 4px;
  }}
  .meta-val {{
    font-size: 18px;
    font-weight: 700;
    color: #0f172a;
  }}
  .table-box {{
    background: #ffffff;
    border: 1.5px solid #FDE68A;
    border-radius: 12px;
    padding: 8px 20px;
  }}
  .row {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 12px 0;
    border-bottom: 1px solid #f1f5f9;
    font-size: 17px;
  }}
  .row:last-child {{
    border-bottom: none;
  }}
  .row-label {{
    color: #475569;
    font-weight: 500;
  }}
  .row-val {{
    font-weight: 700;
    color: #0f172a;
    font-size: 18px;
  }}
  .qty-pill {{
    background: #f0fdfa;
    color: #115e59;
    border: 1px solid #99f6e4;
    padding: 4px 14px;
    border-radius: 8px;
    font-weight: 700;
    font-size: 18px;
  }}
  .total-pill {{
    background: {total_bg};
    color: {total_fg};
    padding: 4px 14px;
    border-radius: 8px;
    font-weight: 700;
    font-size: 19px;
  }}
  .footer {{
    background: #f0fdfa;
    border: 1.5px solid #99f6e4;
    border-radius: 12px;
    padding: 12px 20px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    font-size: 15px;
  }}
  .footer-left {{
    color: #134e4a;
    font-weight: 600;
  }}
  .footer-right {{
    background: #ffffff;
    border: 1.5px solid #99f6e4;
    color: #134e4a;
    font-weight: 700;
    padding: 4px 12px;
    border-radius: 8px;
  }}
</style>
</head>
<body>
  <div class="card">
    <div class="header">
      <div>
        <div class="eyebrow">{e(item["eyebrow"])}</div>
        <div class="supplier">{e(item["supplier"])}</div>
      </div>
      <div class="badge">{e(item["challan_no"])}</div>
    </div>

    <div class="meta-box">
      <div>
        <span class="meta-label">{e(item["date_label"])}</span>
        <span class="meta-val">{e(item["date_val"])}</span>
      </div>
      <div>
        <span class="meta-label">{e(item["po_label"])}</span>
        <span class="meta-val">{e(item["po_val"])}</span>
      </div>
    </div>

    <div class="table-box">
      <div class="row">
        <span class="row-label">{e(item["item_label"])}</span>
        <span class="row-val">{e(item["item_val"])}</span>
      </div>
      <div class="row">
        <span class="row-label">{e(item["qty_label"])}</span>
        <span class="qty-pill">{e(item["qty_val"])}</span>
      </div>
      <div class="row">
        <span class="row-label">{e(item["price_label"])}</span>
        <span class="row-val">{e(item["price_val"])}</span>
      </div>
      <div class="row">
        <span class="row-label">{e(item["total_label"])}</span>
        <span class="total-pill">{e(item["total_val"])}</span>
      </div>
    </div>

    <div class="footer">
      <span class="footer-left">✦ {e(item["footer_left"])}</span>
      <span class="footer-right">{e(item["footer_right"])}</span>
    </div>
  </div>
</body>
</html>"""


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    browser = find_browser()
    print(f"Using browser: {browser}")
    print(f"Output folder: {OUT_DIR}")

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        for item in CHALLANS:
            stem = item["stem"]
            html_path = tmp_dir / f"{stem}.html"
            pdf_path = OUT_DIR / f"{stem}.pdf"
            png_path = OUT_DIR / f"{stem}.png"

            html_path.write_text(build_html(item), encoding="utf-8")

            cmd = [
                browser,
                "--headless=new",
                "--disable-gpu",
                "--no-sandbox",
                "--no-pdf-header-footer",
                f"--print-to-pdf={pdf_path}",
                html_path.as_uri(),
            ]
            subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

            # Crop/render crisp PNG from PDF page 0
            doc = pymupdf.open(str(pdf_path))
            page = doc.load_page(0)
            pix = page.get_pixmap(dpi=200, alpha=False)
            pix.save(str(png_path))
            doc.close()

            print(f"Generated: {pdf_path.name} ({pdf_path.stat().st_size:,} B) + {png_path.name} ({pix.width}x{pix.height})")

    readme = OUT_DIR / "README.txt"
    readme.write_text(
        "SupplyChain Guardian AI — Local Demo Challans (PNG + PDF)\n"
        "=========================================================\n\n"
        "01_Bangla_Simulated_Challan_PO409_Pass (.png/.pdf)\n"
        "  PO Ref: PO #409 | CH-2026-0842 | 1200 kg x $3.20 = $3,840.00 -> PASS\n\n"
        "02_Bangla_Simulated_Challan_PO409_Mismatch (.png/.pdf)\n"
        "  PO Ref: PO #409 | CH-2026-0849 | 850 kg x $3.45 = $2,932.50 (printed $3,180.00) -> 422 MISMATCH\n\n"
        "03_English_Challan_PO409_Pass (.png/.pdf)\n"
        "  PO Ref: PO #409 | CH-2026-0409-A | 1200 kg x $3.20 = $3,840.00 -> PASS\n\n"
        "04_English_Challan_PO409_Mismatch (.png/.pdf)\n"
        "  PO Ref: PO #409 | CH-2026-0409-B | 850 kg x $3.45 = $2,932.50 (printed $3,180.00) -> 422 MISMATCH\n\n"
        "05_Bangla_Trim_Challan_PO412_Pass (.png/.pdf)\n"
        "  CH-2026-0855 | 5000 pcs x $0.14 = $700.00 -> PASS\n"
        "  Tip: Keep PO Ref as 'PO #409' in the UI when uploading from the browser\n"
        "  (PO #409 has both kg & pcs BOM lines; PO #412 only has a kg yarn BOM line).\n",
        encoding="utf-8",
    )
    print(f"Wrote {readme.name}")


if __name__ == "__main__":
    main()
