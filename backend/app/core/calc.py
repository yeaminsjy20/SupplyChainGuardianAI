from decimal import Decimal, ROUND_HALF_UP
import re
import unicodedata
from app.core.contract import Directive, Verdict, CANONICAL_VERDICT_DIRECTIVE_MAP

BANGLA_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def to_decimal(val: float | int | str | Decimal, default: str = "0") -> Decimal:
    try:
        d = Decimal(str(val))
        return d if d.is_finite() else Decimal(default)
    except Exception:
        return Decimal(default)


def normalize_bangla_numerals(raw: str) -> str:
    norm = unicodedata.normalize("NFKC", raw).translate(BANGLA_DIGITS)
    norm = re.sub(r"(?<=\d),(?=\d)", "", norm)
    return norm.strip()


def parse_clean_decimal(raw: str) -> Decimal:
    cleaned = normalize_bangla_numerals(raw)
    m = re.search(r"-?\d+(?:\.\d+)?", cleaned)
    return to_decimal(m.group(0)) if m else Decimal("0")


def verify_challan_math(qty: Decimal, unit_price: Decimal, total: Decimal, tol: Decimal = Decimal("0.01")) -> tuple[bool, Decimal]:
    expected = (qty * unit_price).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    diff = abs(expected - total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    return (qty > 0 and unit_price >= 0 and diff <= tol), expected


def bom_required_kg(po_qty: int, grams_per_unit: int, wastage_pct: float) -> int:
    if po_qty <= 0 or grams_per_unit <= 0:
        return 0
    w = max(Decimal("0"), to_decimal(wastage_pct))
    req = (Decimal(po_qty) * Decimal(grams_per_unit) * (Decimal("1") + w / Decimal("100"))) / Decimal("1000")
    return int(req.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def evaluate_switch(
    deficit_kg: int,
    moq_kg: int,
    ud_days: int,
    days_to_cutoff: int,
    air_freight_usd: Decimal,
    mill_premium_usd: Decimal,
    ud_fee_usd: Decimal,
    partial_air_freight: bool = False,
    mill_lead_days: int = 2,
    tonnes: float = 2.5,
    km: float = 7500.0,
) -> dict:
    effective_air = (air_freight_usd * Decimal("0.5") if partial_air_freight else air_freight_usd).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    net_savings = (effective_air - mill_premium_usd - ud_fee_usd).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    mill_delivery_day = ud_days + mill_lead_days
    misses_cutoff = mill_delivery_day > days_to_cutoff
    below_moq = deficit_kg > 0 and deficit_kg < moq_kg
    deadstock_kg = max(0, moq_kg - deficit_kg) if below_moq else 0
    buffer_days = days_to_cutoff - mill_delivery_day

    if deficit_kg <= 0:
        feasible = False
        confidence_pct = 100
        verdict = Verdict.NO_SHORTAGE
    elif misses_cutoff:
        feasible = False
        confidence_pct = 14
        verdict = Verdict.BLOCKED_CUTOFF
    elif net_savings <= Decimal("0"):
        feasible = False
        confidence_pct = 35
        verdict = Verdict.NOT_ECONOMICAL
    elif below_moq:
        feasible = True
        confidence_pct = 71 if buffer_days <= 1 else 84 if buffer_days <= 3 else 92
        verdict = Verdict.FEASIBLE_WITH_DEADSTOCK
    else:
        feasible = True
        confidence_pct = 71 if buffer_days <= 1 else 84 if buffer_days <= 3 else 92
        verdict = Verdict.SUPPORTED_APPROVED

    co2e_exact = round(max(0.0, tonnes) * max(0.0, km) * (602.0 - 14.0) / 1_000_000.0, 4)
    co2e_avoided = round(co2e_exact, 2)

    return {
        "feasible": feasible,
        "misses_cutoff": misses_cutoff,
        "mill_delivery_day": mill_delivery_day,
        "mill_lead_days": mill_lead_days,
        "below_moq": below_moq,
        "deadstock_kg": deadstock_kg,
        "confidence_pct": confidence_pct,
        "effective_air_freight_usd": float(effective_air),
        "net_savings_usd": float(net_savings),
        "co2e_avoided_exact_tonnes": co2e_exact,
        "co2e_avoided_tonnes": co2e_avoided,
        "co2e_inputs": {
            "tonnes": float(tonnes),
            "km": float(km),
            "air_g_per_tkm": 602,
            "ocean_g_per_tkm": 14,
        },
        "cutoff_boundary_note": (
            f"Simplified cut-off rule: ud_days ({ud_days}) + mill_lead_days ({mill_lead_days}) "
            f"<= days_to_cutoff ({days_to_cutoff}); not a full vessel sailing schedule."
        ),
        "verdict": verdict,
        "directive": CANONICAL_VERDICT_DIRECTIVE_MAP[verdict],
    }


def sanitize_spreadsheet_cell(value: str) -> str:
    """Prevent CSV/Excel formula injection (S8)."""
    s = str(value)
    if s.startswith(FORMULA_PREFIXES):
        return "'" + s
    return s
