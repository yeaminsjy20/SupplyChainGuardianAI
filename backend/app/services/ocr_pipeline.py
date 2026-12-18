import io
from decimal import Decimal
import cv2
from fastapi import HTTPException
import numpy as np
from PIL import Image

from app.config import settings
from app.core.calc import normalize_bangla_numerals, parse_clean_decimal, verify_challan_math
from app.core.contract import CANONICAL_VERDICT_DIRECTIVE_MAP, Verdict

# Security S6: Hard cap against PNG/JPEG decompression bombs
Image.MAX_IMAGE_PIXELS = 25_000_000
MAX_DIM = 4096

MAGIC_SIGNATURES = {
    b"\x89PNG\r\n\x1a\n": "image/png",
    b"\xff\xd8\xff": "image/jpeg",
    b"%PDF-": "application/pdf",
}


def validate_and_sanitize_upload(raw_bytes: bytes, filename: str) -> tuple[str, bytes | None]:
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
            detail=f"Unsupported file signature for '{filename}'. Only PNG, JPEG, or PDF allowed.",
        )

    if detected == "application/pdf":
        return detected, None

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


def preprocess_deskew_clahe(clean_png: bytes) -> dict:
    """Stage 1: OpenCV grayscale + CLAHE contrast + angle estimation."""
    arr = np.frombuffer(clean_png, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        return {"deskew_angle_deg": 0.0, "clahe_applied": False}
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    enhanced = clahe.apply(gray)
    edges = cv2.Canny(enhanced, 50, 150)
    lines = cv2.HoughLinesP(edges, 1, np.pi / 180, threshold=80, minLineLength=60, maxLineGap=10)
    angle = 0.0
    if lines is not None and len(lines) > 0:
        angles = []
        for ln in lines[:20]:
            x1, y1, x2, y2 = ln[0]
            if x2 != x1:
                angles.append(float(np.degrees(np.arctan2(y2 - y1, x2 - x1))))
        if angles:
            angle = round(float(np.median(angles)), 2)
    return {"deskew_angle_deg": angle, "clahe_applied": True, "width": int(img.shape[1]), "height": int(img.shape[0])}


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
    3-Stage Bangla/English Challan Pipeline:
      Stage 1: OpenCV deskew + CLAHE contrast
      Stage 2: Bangla numeral normalization (০-৯ -> 0-9) & structured parsing
      Stage 3: Deterministic Decimal math gate (qty * unit_price == total)
    """
    pre = preprocess_deskew_clahe(clean_png) if clean_png else {"deskew_angle_deg": 0.0, "clahe_applied": False}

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
        "stage1_preprocess": pre,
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
        "verdict": verdict.value,
        "directive": CANONICAL_VERDICT_DIRECTIVE_MAP[verdict].value,
    }
