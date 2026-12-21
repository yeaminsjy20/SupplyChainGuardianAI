from datetime import datetime, timedelta, timezone
from typing import Callable
import uuid
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt
from pydantic import BaseModel

from app.config import settings

security = HTTPBearer(auto_error=False)

VALID_ROLES = ("Merchandiser", "Factory MD", "Buying House")
JWT_ISSUER = "supplychain-guardian"
JWT_AUDIENCE = "supplychain-guardian-api"


class AuthContext(BaseModel):
    user_id: str
    factory_id: str
    role: str
    buyer_scope_id: str | None = None

    @property
    def is_buying_house(self) -> bool:
        return self.role == "Buying House"


def create_access_token(ctx: AuthContext) -> str:
    now = datetime.now(timezone.utc)
    exp = now + timedelta(minutes=settings.effective_jwt_expire_minutes)
    payload = {
        "sub": ctx.user_id,
        "factory_id": ctx.factory_id,
        "role": ctx.role,
        "buyer_scope_id": ctx.buyer_scope_id,
        "iss": JWT_ISSUER,
        "aud": JWT_AUDIENCE,
        "iat": now,
        "jti": uuid.uuid4().hex,
        "exp": exp,
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(security),
) -> AuthContext:
    if creds is None or not creds.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing bearer token.",
        )
    try:
        payload = jwt.decode(
            creds.credentials,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
            issuer=JWT_ISSUER,
            audience=JWT_AUDIENCE,
            options={"require": ["exp", "iat", "sub"]},
        )
        role = payload.get("role")
        if role not in VALID_ROLES:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid role claim.")
        return AuthContext(
            user_id=str(payload["sub"]),
            factory_id=str(payload["factory_id"]),
            role=role,
            buyer_scope_id=payload.get("buyer_scope_id"),
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token.",
        ) from exc


def require_roles(*allowed_roles: str) -> Callable[[AuthContext], AuthContext]:
    def dependency(user: AuthContext = Depends(get_current_user)) -> AuthContext:
        if user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{user.role}' is not permitted for this resource.",
            )
        return user

    return dependency


# Strict allowlist schemas for Buying House (S4: financial fields do not exist on schema)
class BuyingHousePoOut(BaseModel):
    id: str
    po_number: str
    buyer_code: str
    style: str
    qty: int
    etd: str
    days_to_cutoff: int
    vessel_name: str
    bom_readiness_pct: int
    status: str
    risk: str
    supplier_name: str
    notes: str
    privacy_masked: bool = True


class BuyingHouseSwitchOut(BaseModel):
    feasible: bool
    misses_cutoff: bool
    mill_delivery_day: int
    below_moq: bool
    deadstock_kg: int
    confidence_pct: int
    co2e_avoided_tonnes: float
    verdict: str
    directive: str
    privacy_masked: bool = True


class BuyingHouseSupplierOut(BaseModel):
    id: str
    name: str
    location: str
    specialty: str
    buyer_approved: bool
    risk_level: str
    privacy_masked: bool = True
