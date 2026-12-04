"""Condición tributaria declarada por empresa; sin reescribir ventas previas."""

from decimal import Decimal, InvalidOperation

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.models import CompanyTaxChange, Tenant

TWO_PLACES = Decimal("0.01")


def normalize_tax_settings(
    status: str,
    vat_scope: str | None = None,
    default_vat_rate: Decimal | str | float | None = None,
) -> tuple[str, str, Decimal]:
    """Normaliza `(status, vat_scope, default_vat_rate)` manteniendo retrocompatibilidad."""
    if status in ("not_responsible", "pending"):
        return status, "none", Decimal("0.00")
    if status != "responsible":
        raise HTTPException(422, "Condición de IVA inválida.")
    scope = vat_scope if vat_scope in ("all_products", "per_product") else "per_product"
    if default_vat_rate is None or str(default_vat_rate).strip() == "":
        rate = Decimal("19.00") if scope == "all_products" else Decimal("0.00")
    else:
        try:
            rate = Decimal(str(default_vat_rate).replace(",", ".").strip()).quantize(TWO_PLACES)
        except (InvalidOperation, ValueError) as exc:
            raise HTTPException(422, "Tarifa de IVA inválida.") from exc
    if not rate.is_finite() or rate < Decimal("0.00") or rate > Decimal("100.00"):
        raise HTTPException(422, "Tarifa de IVA fuera de rango (0 a 100).")
    if scope == "all_products" and rate <= Decimal("0.00"):
        rate = Decimal("19.00")
    return "responsible", scope, rate


def tax_profile(db: Session, tenant_id: str) -> dict:
    rows = db.scalars(
        select(CompanyTaxChange)
        .where(CompanyTaxChange.tenant_id == tenant_id)
        .order_by(CompanyTaxChange.revision.desc())
    ).all()
    latest = rows[0] if rows else None
    if latest:
        st, scope, default_rate = normalize_tax_settings(
            latest.status,
            getattr(latest, "vat_scope", None),
            getattr(latest, "default_vat_rate", None),
        )
    else:
        st, scope, default_rate = "pending", "none", Decimal("0.00")
    history = []
    for r in rows:
        r_st, r_scope, r_rate = normalize_tax_settings(
            r.status, getattr(r, "vat_scope", None), getattr(r, "default_vat_rate", None)
        )
        history.append(
            {
                "revision": r.revision,
                "status": r_st,
                "vat_scope": r_scope,
                "default_vat_rate": str(r_rate),
                "reason": r.reason,
                "changed_at": r.changed_at.isoformat(),
                "changed_by": r.changed_by,
            }
        )
    return {
        "status": st,
        "vat_scope": scope,
        "default_vat_rate": str(default_rate),
        "revision": latest.revision if latest else 0,
        "history": history,
    }


def sale_tax_policy(db: Session, tenant_id: str, expected_revision: int | None = None) -> dict:
    db.scalar(select(Tenant).where(Tenant.id == tenant_id).with_for_update())
    profile = tax_profile(db, tenant_id)
    if expected_revision is not None and expected_revision != profile["revision"]:
        raise HTTPException(
            409, "Cambió la condición de IVA. Recarga y revisa el total antes de vender."
        )
    if profile["status"] == "pending":
        raise HTTPException(409, "Confirma la condición de IVA de la empresa antes de registrar ventas.")
    return profile


def effective_vat_rate(profile: dict, product_rate: Decimal) -> Decimal:
    if profile["status"] != "responsible":
        return Decimal("0.00")
    if profile.get("vat_scope") == "all_products":
        return Decimal(str(profile.get("default_vat_rate") or "19.00")).quantize(TWO_PLACES)
    return product_rate
