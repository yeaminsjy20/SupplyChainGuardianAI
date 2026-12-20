import io
import re
import shutil
from decimal import Decimal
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


def get_tesseract_languages() -> list[str]:
    """Return available Tesseract languages without crashing if binary is absent."""
    if pytesseract is None or not shutil.which("tesseract"):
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
            detail=f"Unsupported file signature for '{filename}'. Only PNG or JPEG images are allowed.",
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


def _group_ocr_words_into_rows(data: dict, row_tol_px: int = 16) -> list[list[dict]]:
    """Group pytesseract image_to_data words into horizontal rows by `top` coordinate."""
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
        words.append({
            "text": txt,
            "conf": round(conf / 100.0, 3),
            "left": int(data["left"][i]),
            "top": int(data["top"][i]),
            "width": int(data["width"][i]),
            "height": int(data["height"][i]),
        })

    words.sort(key=lambda w: (w["top"], w["left"]))
    rows: list[list[dict]] = []
    for w in words:
        placed = False
        for row in rows:
            if abs(w["top"] - row[0]["top"]) <= row_tol_px:
                row.append(w)
                placed = True
                break
        if not placed:
            rows.append([w])
    for row in rows:
        row.sort(key=lambda w: w["left"])
    return rows


def _extract_fields_from_rows(rows: list[list[dict]]) -> list[dict]:
    """Pair qty, unit_price, and total labels with their numeric values on grouped rows."""
    label_map = {
        "qty": ("qty", "quantity", "kg", "পরিমাণ"),
        "unit_price": ("rate", "unit", "price", "দর"),
        "total": ("total", "amount", "মোট"),
    }
    found: dict[str, dict] = {}
    num_re = re.compile(r"^\$?[০-৯0-9][০-৯0-9,]*(?:\.[০-৯0-9]+)?$")

    for row in rows:
        row_text = " ".join(w["text"] for w in row).lower()
        for field_name, keywords in label_map.items():
            if field_name in found:
                continue
            if any(k in row_text for k in keywords):
                # Pick the rightmost numeric token on that row
                for w in reversed(row):
                    if num_re.match(w["text"]):
                        norm_val = float(parse_clean_decimal(w["text"]))
                        found[field_name] = {
                            "name": field_name,
                            "raw": w["text"],
                            "normalized": norm_val,
                            "confidence": w["conf"],
                            "box": [w["left"], w["top"], w["width"], w["height"]],
                        }
                        break

    return [found[k] for k in ("qty", "unit_price", "total") if k in found]


def run_image_ocr_extraction(
    challan_no: str,
    po_number: str,
    supplier_name: str,
    material: str,
    clean_png: bytes,
    unit: str = "kg",
) -> dict:
    """
    Phase 3 (B4) Image OCR Pipeline:
      - Deskews + CLAHE enhances the uploaded PNG (returns corrected bytes)
      - Runs pytesseract.image_to_data (ben+eng when available, else eng)
      - Groups words into rows and pairs qty/rate/total with bounding boxes
      - Never injects sample defaults when OCR cannot read a field
    """
    enhanced_png, pre_meta = preprocess_deskew_clahe(clean_png)
    langs = get_tesseract_languages()
    fields: list[dict] = []
    engine = "tesseract_unavailable"

    if pytesseract is not None and langs:
        lang_str = "ben+eng" if ("ben" in langs and "eng" in langs) else ("eng" if "eng" in langs else langs[0])
        engine = "tesseract"
        try:
            with Image.open(io.BytesIO(enhanced_png)) as pil_img:
                data = pytesseract.image_to_data(pil_img, lang=lang_str, output_type=TessOutput.DICT)
            rows = _group_ocr_words_into_rows(data)
            fields = _extract_fields_from_rows(rows)
        except Exception:
            fields = []

    by_name = {f["name"]: f for f in fields}
    qty_dec = Decimal(str(by_name["qty"]["normalized"])) if "qty" in by_name else Decimal("0")
    price_dec = Decimal(str(by_name["unit_price"]["normalized"])) if "unit_price" in by_name else Decimal("0")
    total_dec = Decimal(str(by_name["total"]["normalized"])) if "total" in by_name else Decimal("0")

    passed, expected = verify_challan_math(qty_dec, price_dec, total_dec)
    all_present = all(k in by_name for k in ("qty", "unit_price", "total"))
    all_confident = all_present and all(by_name[k]["confidence"] >= CONFIDENCE_THRESHOLD for k in ("qty", "unit_price", "total"))
    needs_review = (not all_present) or (not all_confident) or (not passed)
    verdict = Verdict.SUPPORTED_APPROVED if (passed and not needs_review) else Verdict.MATH_MISMATCH

    return {
        "challan_no": challan_no,
        "po_number": po_number,
        "supplier_name": supplier_name,
        "material": material,
        "unit": unit,
        "engine": engine,
        "tesseract_languages": langs,
        "stage1_preprocess": pre_meta,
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
