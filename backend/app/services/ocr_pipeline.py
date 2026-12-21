import base64
import io
import os
from pathlib import Path
import re
import shutil
from decimal import Decimal
import unicodedata
import cv2
from fastapi import HTTPException
import numpy as np
from PIL import Image

try:
    import pytesseract
    from pytesseract import Output as TessOutput
except ImportError:  # pragma: no cover
    pytesseract = None
    TessOutput = None

try:
    import pymupdf
except ImportError:  # pragma: no cover
    pymupdf = None

from app.config import settings
from app.core.calc import normalize_bangla_numerals, parse_clean_decimal, verify_challan_math
from app.core.contract import CANONICAL_VERDICT_DIRECTIVE_MAP, Verdict

# Security S6: Hard cap against PNG/JPEG decompression bombs
Image.MAX_IMAGE_PIXELS = 25_000_000
MAX_DIM = 4096
CONFIDENCE_THRESHOLD = 0.70

MAGIC_SIGNATURES = {
    b"\x89PNG\r\n\x1a\n": "image/png",
    b"\xff\xd8\xff": "image/jpeg",
    b"%PDF-": "application/pdf",
}


BACKEND_DIR = Path(__file__).resolve().parents[2]
LOCAL_TESSDATA_DIR = BACKEND_DIR / "tessdata"
WINDOWS_TESSERACT_CANDIDATES = (
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
)


def _configure_tesseract() -> str | None:
    """Auto-discover Tesseract executable and bundled backend/tessdata on Windows/Linux/macOS."""
    if pytesseract is None:
        return None

    exe = os.environ.get("TESSERACT_CMD") or shutil.which("tesseract")
    if not exe or not Path(exe).exists():
        for cand in WINDOWS_TESSERACT_CANDIDATES:
            if Path(cand).exists():
                exe = cand
                break
        else:
            exe = None

    if exe:
        pytesseract.pytesseract.tesseract_cmd = exe

    if LOCAL_TESSDATA_DIR.is_dir() and any(LOCAL_TESSDATA_DIR.glob("*.traineddata")):
        cur_prefix = os.environ.get("TESSDATA_PREFIX", "")
        has_ben_in_cur = bool(cur_prefix) and (Path(cur_prefix) / "ben.traineddata").is_file()
        if not has_ben_in_cur:
            os.environ["TESSDATA_PREFIX"] = str(LOCAL_TESSDATA_DIR)

    return exe


_configure_tesseract()


def get_tesseract_languages() -> list[str]:
    """Return available Tesseract languages without crashing if binary is absent."""
    exe = _configure_tesseract()
    if pytesseract is None or not exe:
        return []
    try:
        return sorted(pytesseract.get_languages(config=""))
    except Exception:
        return []


def validate_and_sanitize_upload(raw_bytes: bytes, filename: str) -> tuple[str, bytes]:
    """Validate size, magic bytes, image dimensions, strip EXIF, and re-encode clean PNG."""
    if not raw_bytes or len(raw_bytes) > settings.max_upload_bytes:
        raise HTTPException(status_code=413, detail="Upload exceeds 10 MB limit or is empty.")

    detected = None
    for sig, mime in MAGIC_SIGNATURES.items():
        if raw_bytes.startswith(sig):
            detected = mime
            break
    if not detected:
        raise HTTPException(
            status_code=415,
            detail=f"Unsupported file signature for '{filename}'. Only PNG, JPEG, or PDF challans are allowed.",
        )

    if detected == "application/pdf":
        if pymupdf is None:
            raise HTTPException(
                status_code=415,
                detail="PyMuPDF is not installed; please upload a PNG or JPEG photo of the challan.",
            )
        try:
            doc = pymupdf.open(stream=raw_bytes, filetype="pdf")
            if doc.page_count < 1:
                raise HTTPException(status_code=400, detail="PDF contains no pages.")
            page = doc.load_page(0)
            pix = page.get_pixmap(dpi=220, alpha=False)
            if pix.width > MAX_DIM or pix.height > MAX_DIM:
                scale = min(MAX_DIM / pix.width, MAX_DIM / pix.height)
                pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
            clean_png = pix.tobytes("png")
            doc.close()
            return detected, clean_png
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Corrupted or unreadable PDF challan.") from exc

    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            if img.width > MAX_DIM or img.height > MAX_DIM:
                raise HTTPException(status_code=400, detail="Image dimensions exceed 4096x4096 limit.")
            rgb = img.convert("RGB")
            buf = io.BytesIO()
            rgb.save(buf, format="PNG")  # Strips EXIF metadata cleanly
            clean_png = buf.getvalue()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Corrupted or unsafe image file.") from exc

    return detected, clean_png


def preprocess_deskew_clahe(clean_png: bytes) -> tuple[bytes, dict]:
    """Stage 1: OpenCV grayscale + CLAHE contrast + deskew. Returns (enhanced_png_bytes, metadata)."""
    arr = np.frombuffer(clean_png, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        return clean_png, {"deskew_angle_deg": 0.0, "clahe_applied": False}

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    enhanced = clahe.apply(gray)
    edges = cv2.Canny(enhanced, 50, 150)
    lines = cv2.HoughLinesP(edges, 1, np.pi / 180, threshold=80, minLineLength=60, maxLineGap=10)
    angle = 0.0
    if lines is not None and len(lines) > 0:
        angles = []
        for ln in lines[:20]:
            coords = np.asarray(ln).reshape(-1)
            if len(coords) < 4:
                continue
            x1, y1, x2, y2 = int(coords[0]), int(coords[1]), int(coords[2]), int(coords[3])
            if x2 != x1:
                a = float(np.degrees(np.arctan2(y2 - y1, x2 - x1)))
                if abs(a) <= 25.0:
                    angles.append(a)
        if angles:
            angle = round(float(np.median(angles)), 2)

    out_img = enhanced
    if abs(angle) >= 0.5:
        h, w = enhanced.shape[:2]
        M = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), angle, 1.0)
        out_img = cv2.warpAffine(enhanced, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)

    ok, enc = cv2.imencode(".png", out_img)
    enhanced_bytes = enc.tobytes() if ok else clean_png
    meta = {
        "deskew_angle_deg": angle,
        "clahe_applied": True,
        "width": int(out_img.shape[1]),
        "height": int(out_img.shape[0]),
    }
    return enhanced_bytes, meta


def _group_ocr_words_into_rows(data: dict, row_tol_px: int | None = None) -> list[list[dict]]:
    """Group pytesseract image_to_data words into horizontal rows by vertical center."""
    words = []
    n = len(data.get("text", []))
    for i in range(n):
        txt = (data["text"][i] or "").strip()
        if not txt:
            continue
        try:
            conf = float(data["conf"][i])
        except Exception:
            conf = -1.0
        if conf < 0:
            continue
        top = int(data["top"][i])
        height = int(data["height"][i])
        words.append({
            "text": txt,
            "conf": round(conf / 100.0, 3),
            "left": int(data["left"][i]),
            "top": top,
            "width": int(data["width"][i]),
            "height": height,
            "mid_y": top + height / 2.0,
        })

    if not words:
        return []

    if row_tol_px is None:
        median_h = float(np.median([w["height"] for w in words])) if words else 16.0
        row_tol_px = max(14, int(round(median_h * 0.75)))

    words.sort(key=lambda w: (w["mid_y"], w["left"]))
    rows: list[list[dict]] = []
    for w in words:
        placed = False
        for row in rows:
            row_mid = sum(item["mid_y"] for item in row) / len(row)
            if abs(w["mid_y"] - row_mid) <= row_tol_px:
                row.append(w)
                placed = True
                break
        if not placed:
            rows.append([w])
    for row in rows:
        row.sort(key=lambda w: w["left"])
    return rows


_NUM_TOKEN_RE = re.compile(r"^[০-৯0-9][০-৯0-9,]*(?:\.[০-৯0-9]+)?$")
_UNIT_SUFFIX_RE = re.compile(r"(?:কেজি|পিস|kgs?|pcs?|pc|/kg|/pcs|[$৳])$", re.IGNORECASE)
_CURRENCY_PREFIX_RE = re.compile(r"^(?:USD|BDT|Tk\.?|\$|৳)", re.IGNORECASE)


def _clean_numeric_token(raw: str) -> str | None:
    """Strip attached currency/unit tokens around English or Bangla numbers."""
    txt = unicodedata.normalize("NFKC", raw).strip()
    txt = txt.strip("()[]{}|:;,")
    prev = None
    while prev != txt:
        prev = txt
        txt = _CURRENCY_PREFIX_RE.sub("", txt).strip()
        txt = _UNIT_SUFFIX_RE.sub("", txt).strip()
        txt = txt.strip("()[]{}|:;,")
    if _NUM_TOKEN_RE.match(txt):
        return txt
    return None


def _extract_fields_from_rows(rows: list[list[dict]]) -> list[dict]:
    """Pair qty, unit_price, and total labels with their numeric values on grouped rows."""
    primary_labels: dict[str, tuple[str, ...]] = {
        "qty": ("পরিমাণ", "quantity", "qty"),
        "unit_price": ("একক দর", "unit price", "unit_price", "price", "rate", "দর"),
        "total": ("মোট মূল্য", "total", "amount", "মোট"),
    }
    fallback_labels: dict[str, tuple[str, ...]] = {
        "qty": ("kg",),
        "unit_price": ("unit",),
        "total": (),
    }
    found: dict[str, dict] = {}

    def _scan_pass(labels_by_field: dict[str, tuple[str, ...]]) -> None:
        for row in rows:
            row_text = unicodedata.normalize("NFKC", " ".join(w["text"] for w in row)).lower()
            for field_name, keywords in labels_by_field.items():
                if not keywords or field_name in found:
                    continue
                if any(k in row_text for k in keywords):
                    # Avoid matching item description lines like "(৩০এস · ১৮০ জিএসএম)" for qty/price
                    if field_name == "qty" and ("মালামাল" in row_text or "বিবরণ" in row_text or "item" in row_text):
                        continue
                    for w in reversed(row):
                        cleaned = _clean_numeric_token(w["text"])
                        if cleaned is not None:
                            norm_val = float(parse_clean_decimal(cleaned))
                            if norm_val <= 0 and field_name in ("qty", "unit_price", "total"):
                                continue
                            found[field_name] = {
                                "name": field_name,
                                "raw": w["text"],
                                "normalized": norm_val,
                                "confidence": w["conf"],
                                "box": [w["left"], w["top"], w["width"], w["height"]],
                            }
                            break

    _scan_pass(primary_labels)
    _scan_pass(fallback_labels)
    return [found[k] for k in ("qty", "unit_price", "total") if k in found]


def _extract_pdf_text_rows(pdf_bytes: bytes, target_width: int, target_height: int) -> list[list[dict]]:
    """Extract positioned words from a digital PDF text layer scaled to rendered PNG coordinates."""
    if pymupdf is None or not pdf_bytes:
        return []
    try:
        doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
        if doc.page_count < 1:
            doc.close()
            return []
        page = doc.load_page(0)
        rect = page.rect
        sx = target_width / rect.width if rect.width else 1.0
        sy = target_height / rect.height if rect.height else 1.0
        raw_words = page.get_text("words") or []
        doc.close()
    except Exception:
        return []

    if not raw_words:
        return []

    data: dict[str, list] = {"text": [], "conf": [], "left": [], "top": [], "width": [], "height": []}
    for rw in raw_words:
        x0, y0, x1, y1, txt = float(rw[0]), float(rw[1]), float(rw[2]), float(rw[3]), str(rw[4]).strip()
        if not txt:
            continue
        data["text"].append(txt)
        data["conf"].append(99.0)
        data["left"].append(int(round(x0 * sx)))
        data["top"].append(int(round(y0 * sy)))
        data["width"].append(max(1, int(round((x1 - x0) * sx))))
        data["height"].append(max(1, int(round((y1 - y0) * sy))))

    return _group_ocr_words_into_rows(data)


_CHALLAN_NO_RE = re.compile(r"\b(CH[-\s]?[A-Z0-9]+(?:-[A-Z0-9]+)*)\b", re.IGNORECASE)
_PO_RE = re.compile(r"\bPO\s*#?\s*([০-৯0-9]{2,6})\b", re.IGNORECASE)
_DATE_RE = re.compile(r"([০-৯0-9]{1,2}[/\-\.][০-৯0-9]{1,2}[/\-\.][০-৯0-9]{2,4})")


def _extract_document_metadata(rows: list[list[dict]], fields_by_name: dict[str, dict]) -> dict:
    """Extract supplier, challan_no, date, po_number, material, unit, and full raw_text from OCR/PDF rows."""
    row_texts = [" ".join(w["text"] for w in row).strip() for row in rows if row]
    raw_text = "\n".join(row_texts)

    challan_no = ""
    for line in row_texts:
        for m in _CHALLAN_NO_RE.finditer(line):
            cand = m.group(1)
            if any(ch.isdigit() for ch in cand):
                challan_no = cand.replace(" ", "-").upper()
                break
        if challan_no:
            break

    po_number = ""
    for line in row_texts:
        m = _PO_RE.search(line)
        if m:
            po_digits = normalize_bangla_numerals(m.group(1))
            po_number = f"PO #{po_digits}"
            break

    date_text = ""
    for line in row_texts:
        m = _DATE_RE.search(line)
        if m:
            date_text = m.group(1)
            break

    supplier_name = ""
    eyebrow_idx = -1
    for i, line in enumerate(row_texts):
        low = line.lower()
        if any(k in low for k in ("simulated scanned paper challan", "delivery challan", "ডেলিভারি চালান")):
            eyebrow_idx = i
            continue
        if any(low.startswith(p) for p in ("supplier:", "vendor:", "সাপ্লায়ার:", "সরবরাহকারী:")):
            supplier_name = line.split(":", 1)[1].strip()
            break
    if not supplier_name and eyebrow_idx >= 0 and eyebrow_idx + 1 < len(row_texts):
        cand = row_texts[eyebrow_idx + 1]
        if challan_no:
            cand = cand.replace(challan_no, "").strip(" |-·")
        if cand and not _DATE_RE.search(cand) and not _PO_RE.search(cand):
            supplier_name = cand

    material = ""
    for line in row_texts:
        low = line.lower()
        for marker in ("(item)", "material description", "item description", "বিবরণ:", "description:"):
            pos = low.find(marker)
            if pos != -1:
                after = line[pos + len(marker):].strip(" :-|")
                if after:
                    material = after
                    break
        if material:
            break
        if ("মালামালের" in line or "বিবরণ" in line) and len(line.split()) >= 3:
            cleaned = re.sub(r"^.*?(\(item\)|বিবরণ\s*:?)", "", line, flags=re.IGNORECASE).strip(" :-|")
            if cleaned:
                material = cleaned
                break

    unit = ""
    qty_display = ""
    for line in row_texts:
        low = unicodedata.normalize("NFKC", line).lower()
        if any(k in low for k in ("পরিমাণ", "quantity", "qty")):
            if "পিস" in low or re.search(r"\bpcs?\b", low):
                unit = "pcs"
            elif "কেজি" in low or re.search(r"\bkgs?\b", low):
                unit = "kg"
            if "qty" in fields_by_name:
                raw_q = fields_by_name["qty"]["raw"]
                qty_display = raw_q if any(u in raw_q.lower() for u in ("কেজি", "পিস", "kg", "pcs")) else (
                    f"{raw_q} {'পিস' if unit == 'pcs' else 'কেজি'}" if re.search(r"[০-৯]", raw_q) else (
                        f"{raw_q} {unit}" if unit else raw_q
                    )
                )
            break

    return {
        "raw_text": raw_text,
        "challan_no": challan_no,
        "date_text": date_text,
        "po_number": po_number,
        "supplier_name": supplier_name,
        "material": material,
        "unit": unit,
        "qty_display": qty_display,
        "price_display": fields_by_name["unit_price"]["raw"] if "unit_price" in fields_by_name else "",
        "total_display": fields_by_name["total"]["raw"] if "total" in fields_by_name else "",
    }


def run_image_ocr_extraction(
    challan_no: str,
    po_number: str,
    supplier_name: str,
    material: str,
    clean_png: bytes,
    unit: str = "kg",
    pdf_bytes: bytes | None = None,
) -> dict:
    """
    Isolated Full-Text Image + PDF OCR Pipeline:
      - Deskews + CLAHE enhances the uploaded PNG (or 220 DPI rasterized PDF page 0)
      - Extracts exact Unicode text layer for digital PDFs via PyMuPDF
      - Runs pytesseract.image_to_data (ben+eng) for images/scanned PDFs or missing fields
      - Parses supplier, challan_no, date, po_number, material, unit, qty, unit_price, total + raw_text
      - Returns preview_data_url so PDFs and images render identically in the UI
      - Never injects sample defaults when OCR cannot read a field
    """
    enhanced_png, pre_meta = preprocess_deskew_clahe(clean_png)
    langs = get_tesseract_languages()
    fields_by_name: dict[str, dict] = {}
    selected_rows: list[list[dict]] = []
    engine = "tesseract_unavailable"
    used_tesseract = False
    used_pdf_text = False

    if pdf_bytes:
        w = int(pre_meta.get("width") or 1)
        h = int(pre_meta.get("height") or 1)
        if w <= 1 or h <= 1:
            with Image.open(io.BytesIO(clean_png)) as pil_dim:
                w, h = pil_dim.size
        pdf_rows = _extract_pdf_text_rows(pdf_bytes, w, h)
        if pdf_rows:
            selected_rows = pdf_rows
        pdf_fields = _extract_fields_from_rows(pdf_rows)
        if pdf_fields:
            for pf in pdf_fields:
                fields_by_name[pf["name"]] = pf
            used_pdf_text = True

    if pytesseract is not None and langs and not all(k in fields_by_name for k in ("qty", "unit_price", "total")):
        lang_str = "ben+eng" if ("ben" in langs and "eng" in langs) else ("eng" if "eng" in langs else langs[0])
        engine = "tesseract"
        try:
            with Image.open(io.BytesIO(enhanced_png)) as pil_img:
                data = pytesseract.image_to_data(
                    pil_img,
                    lang=lang_str,
                    config="--oem 1 --psm 6",
                    output_type=TessOutput.DICT,
                )
            rows = _group_ocr_words_into_rows(data)
            if not selected_rows or len(rows) > len(selected_rows):
                selected_rows = rows
            tess_fields = _extract_fields_from_rows(rows)
            for f in tess_fields:
                if f["name"] not in fields_by_name:
                    fields_by_name[f["name"]] = f
            used_tesseract = True
        except Exception:
            pass

    if used_pdf_text and used_tesseract:
        engine = "pymupdf+tesseract"
    elif used_pdf_text:
        engine = "pymupdf"
    elif used_tesseract:
        engine = "tesseract"

    fields = [fields_by_name[k] for k in ("qty", "unit_price", "total") if k in fields_by_name]
    meta = _extract_document_metadata(selected_rows, fields_by_name)
    by_name = fields_by_name
    qty_dec = Decimal(str(by_name["qty"]["normalized"])) if "qty" in by_name else Decimal("0")
    price_dec = Decimal(str(by_name["unit_price"]["normalized"])) if "unit_price" in by_name else Decimal("0")
    total_dec = Decimal(str(by_name["total"]["normalized"])) if "total" in by_name else Decimal("0")

    passed, expected = verify_challan_math(qty_dec, price_dec, total_dec)
    all_present = all(k in by_name for k in ("qty", "unit_price", "total"))
    all_confident = all_present and all(by_name[k]["confidence"] >= CONFIDENCE_THRESHOLD for k in ("qty", "unit_price", "total"))
    needs_review = (not all_present) or (not all_confident) or (not passed)
    verdict = Verdict.SUPPORTED_APPROVED if (passed and not needs_review) else Verdict.MATH_MISMATCH

    preview_source = enhanced_png if abs(float(pre_meta.get("deskew_angle_deg") or 0.0)) >= 0.5 else clean_png
    preview_data_url = f"data:image/png;base64,{base64.b64encode(preview_source).decode('ascii')}"

    return {
        "challan_no": challan_no,
        "po_number": po_number,
        "supplier_name": supplier_name,
        "material": material,
        "unit": unit,
        "engine": engine,
        "tesseract_languages": langs,
        "stage1_preprocess": pre_meta,
        "preview_data_url": preview_data_url,
        "raw_text": meta["raw_text"],
        "detected_challan_no": meta["challan_no"],
        "detected_date_text": meta["date_text"],
        "detected_po_number": meta["po_number"],
        "detected_supplier_name": meta["supplier_name"],
        "detected_material": meta["material"],
        "detected_unit": meta["unit"],
        "detected_qty_display": meta["qty_display"],
        "detected_price_display": meta["price_display"],
        "detected_total_display": meta["total_display"],
        "fields": fields,
        "bangla_normalized": {
            "qty": f"{by_name['qty']['raw']} -> {qty_dec}" if "qty" in by_name else "",
            "unit_price": f"{by_name['unit_price']['raw']} -> {price_dec}" if "unit_price" in by_name else "",
            "total": f"{by_name['total']['raw']} -> {total_dec}" if "total" in by_name else "",
        },
        "extracted_qty": float(qty_dec),
        "extracted_unit_price_usd": float(price_dec),
        "extracted_total_usd": float(total_dec),
        "expected_total_usd": float(expected),
        "math_gate_passed": passed,
        "needs_review": needs_review,
        "verdict": verdict.value,
        "directive": CANONICAL_VERDICT_DIRECTIVE_MAP[verdict].value,
    }


def run_ocr_extraction(
    challan_no: str,
    po_number: str,
    supplier_name: str,
    material: str,
    raw_qty: str,
    raw_unit_price: str,
    raw_total: str,
    unit: str = "kg",
    clean_png: bytes | None = None,
) -> dict:
    """
    3-Stage Bangla/English Challan Pipeline (explicit text/sample intake):
      Stage 1: OpenCV deskew + CLAHE contrast
      Stage 2: Bangla numeral normalization (০-৯ -> 0-9) & structured parsing
      Stage 3: Deterministic Decimal math gate (qty * unit_price == total)
    """
    if clean_png:
        _, pre = preprocess_deskew_clahe(clean_png)
    else:
        pre = {"deskew_angle_deg": 0.0, "clahe_applied": False}

    qty_norm = normalize_bangla_numerals(raw_qty)
    price_norm = normalize_bangla_numerals(raw_unit_price)
    total_norm = normalize_bangla_numerals(raw_total)

    qty_dec = parse_clean_decimal(qty_norm)
    price_dec = parse_clean_decimal(price_norm)
    total_dec = parse_clean_decimal(total_norm)

    passed, expected = verify_challan_math(qty_dec, price_dec, total_dec)
    verdict = Verdict.SUPPORTED_APPROVED if passed else Verdict.MATH_MISMATCH

    return {
        "challan_no": challan_no,
        "po_number": po_number,
        "supplier_name": supplier_name,
        "material": material,
        "unit": unit,
        "engine": "manual_json",
        "stage1_preprocess": pre,
        "fields": [
            {"name": "qty", "raw": raw_qty, "normalized": float(qty_dec), "confidence": 1.0, "box": None},
            {"name": "unit_price", "raw": raw_unit_price, "normalized": float(price_dec), "confidence": 1.0, "box": None},
            {"name": "total", "raw": raw_total, "normalized": float(total_dec), "confidence": 1.0, "box": None},
        ],
        "bangla_normalized": {
            "qty": f"{raw_qty} -> {qty_dec}",
            "unit_price": f"{raw_unit_price} -> {price_dec}",
            "total": f"{raw_total} -> {total_dec}",
        },
        "extracted_qty": float(qty_dec),
        "extracted_unit_price_usd": float(price_dec),
        "extracted_total_usd": float(total_dec),
        "expected_total_usd": float(expected),
        "math_gate_passed": passed,
        "needs_review": not passed,
        "verdict": verdict.value,
        "directive": CANONICAL_VERDICT_DIRECTIVE_MAP[verdict].value,
    }
