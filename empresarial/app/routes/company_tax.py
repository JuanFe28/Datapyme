from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.company_tax import normalize_tax_settings, tax_profile
from app.core.dependencies import get_current_context, get_db
from app.core.models import CompanyTaxChange, Product, Tenant, User, utcnow

router = APIRouter(prefix="/api/company/tax", tags=["company-tax"])


class TaxChangeRequest(BaseModel):
    status: Literal["responsible", "not_responsible", "pending"]
    expected_revision: int = Field(ge=0)
    reason: str = Field(min_length=5, max_length=280)
    vat_scope: Literal["none", "all_products", "per_product"] | None = None
    default_vat_rate: Decimal | str | int | float | None = None
    apply_to_products: bool = False


@router.get("")
def get_tax(ctx: tuple[User, Tenant] = Depends(get_current_context), db: Session = Depends(get_db)):
    return tax_profile(db, ctx[1].id)


@router.put("")
def change_tax(
    payload: TaxChangeRequest,
    ctx: tuple[User, Tenant] = Depends(get_current_context),
    db: Session = Depends(get_db),
):
    user, tenant = ctx
    if user.role != "owner":
        raise HTTPException(
            403, "Solo el administrador de la empresa puede cambiar su condición de IVA."
        )
    db.scalar(select(Tenant).where(Tenant.id == tenant.id).with_for_update())
    current = tax_profile(db, tenant.id)
    if current["revision"] != payload.expected_revision:
        raise HTTPException(409, "La configuración cambió. Recarga antes de guardar.")
    reason = payload.reason.strip()
    if len(reason) < 5:
        raise HTTPException(422, "Indica un motivo de al menos cinco caracteres.")
    status, vat_scope, default_rate = normalize_tax_settings(
        payload.status, payload.vat_scope, payload.default_vat_rate
    )
    db.add(
        CompanyTaxChange(
            tenant_id=tenant.id,
            revision=current["revision"] + 1,
            status=status,
            vat_scope=vat_scope,
            default_vat_rate=default_rate,
            reason=reason,
            changed_by=user.id,
        )
    )
    updated_products = 0
    if payload.apply_to_products:
        target_rate = (
            default_rate
            if status == "responsible" and vat_scope == "all_products"
            else (Decimal("0.00") if status == "not_responsible" else None)
        )
        if target_rate is not None:
            now = utcnow()
            prods = (
                db.query(Product)
                .filter(
                    Product.tenant_id == tenant.id,
                    Product.is_training_data.is_(False),
                    Product.is_active.is_(True),
                )
                .all()
            )
            for prod in prods:
                if Decimal(str(prod.vat_rate)) != target_rate:
                    prod.vat_rate = target_rate
                    prod.updated_at = now
                    updated_products += 1
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Otro usuario modificó la configuración. Recarga.") from exc
    result = tax_profile(db, tenant.id)
    result["updated_products_count"] = updated_products
    return result
