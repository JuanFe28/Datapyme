"""Rutas del Dashboard Adaptativo, Personalización de UI y Preferencias (Sprint 3, Act. 3.4)."""

import json
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Literal
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import String, cast, func, or_
from sqlalchemy.orm import Session

from app.analytics.action_advisor import compute_weekly_action_plan
from app.analytics.kpis import get_tenant_kpis_payload
from app.analytics.profitability import get_tenant_profitability_payload
from app.core.commercial_service import serialize_product
from app.core.company_tax import tax_profile
from app.core.dependencies import SESSION_COOKIE, get_current_context, get_db
from app.core.jinja_filters import serialize_sale
from app.core.models import (
    CompanyUIPreference,
    InventoryMovement,
    LegalConsent,
    Product,
    Sale,
    SaleItem,
    SaleTaxSnapshot,
    Tenant,
    User,
    UserViewSetting,
    utcnow,
)
from app.core.pilot import invitation
from app.core.schemas import TourCompleteRequest, ViewModeUpdate
from app.forecast.stats import get_tenant_forecast_payload
from app.ui.ui_personalization_service import (
    DiagnosisInput,
    PriorityProfile,
    build_layout_config,
    compute_priority_weights,
)

router = APIRouter(tags=["dashboard"])


def load_tenant_profile(db: Session, tenant_id: str) -> PriorityProfile:
    """Carga el perfil de ponderación adaptativa calculado a partir del diagnóstico."""
    pref = db.query(CompanyUIPreference).filter_by(tenant_id=tenant_id).first()
    if not pref:
        return compute_priority_weights(DiagnosisInput())
    diag_dict = pref.diagnosis_answers or {}
    diag_in = DiagnosisInput(
        M10=diag_dict.get("M10", []),
        M12=diag_dict.get("M12", []),
        M17=diag_dict.get("M17", ""),
        M07=diag_dict.get("M07", []),
        M08=diag_dict.get("M08", []),
        M13=diag_dict.get("M13", "No"),
        M15=diag_dict.get("M15", []),
    )
    return compute_priority_weights(diag_in)


@router.get("/api/ui/layout")
def get_ui_layout(
    ctx: tuple[User, Tenant] = Depends(get_current_context),
    db: Session = Depends(get_db),
):
    user, tenant = ctx
    view_setting = db.query(UserViewSetting).filter_by(user_id=user.id, tenant_id=tenant.id).first()
    mode: Literal["personalized", "general"] = (
        view_setting.view_mode
        if view_setting and view_setting.view_mode == "general"
        else "personalized"
    )
    profile = load_tenant_profile(db, tenant.id)
    return build_layout_config(profile, view_mode=mode)


@router.put("/api/ui/view-mode")
def update_view_mode(
    payload: ViewModeUpdate,
    ctx: tuple[User, Tenant] = Depends(get_current_context),
    db: Session = Depends(get_db),
):
    user, tenant = ctx
    view_setting = db.query(UserViewSetting).filter_by(user_id=user.id, tenant_id=tenant.id).first()
    if not view_setting:
        view_setting = UserViewSetting(
            user_id=user.id,
            tenant_id=tenant.id,
            view_mode=payload.view_mode,
        )
        db.add(view_setting)
    else:
        view_setting.view_mode = payload.view_mode
        view_setting.updated_at = utcnow()
    db.commit()
    profile = load_tenant_profile(db, tenant.id)
    return build_layout_config(profile, view_mode=payload.view_mode)


@router.get("/api/tenants/{target_tenant_id}/preferences")
def get_tenant_preferences(
    target_tenant_id: str,
    ctx: tuple[User, Tenant] = Depends(get_current_context),
    db: Session = Depends(get_db),
):
    _, tenant = ctx
    if target_tenant_id != tenant.id:
        raise HTTPException(status_code=404, detail="Recurso no encontrado.")
    pref = db.query(CompanyUIPreference).filter_by(tenant_id=tenant.id).first()
    if not pref:
        raise HTTPException(status_code=404, detail="Recurso no encontrado.")
    return {
        "tenant_id": pref.tenant_id,
        "primary_focus": pref.primary_focus,
        "priority_weights": pref.priority_weights,
        "preferred_chart_density": pref.preferred_chart_density,
    }


def build_pagination_window(current_page: int, total_pages: int) -> list[int | None]:
    """Genera números de página con elipsis (None) para salto directo rápido."""
    if total_pages <= 1:
        return [1]
    keep = {1, total_pages}
    for p in range(max(1, current_page - 2), min(total_pages, current_page + 2) + 1):
        keep.add(p)
    window: list[int | None] = []
    for p in sorted(keep):
        if window:
            prev = window[-1]
            if prev is not None:
                if p - prev == 2:
                    window.append(prev + 1)
                elif p - prev > 2:
                    window.append(None)
        window.append(p)
    return window


def _attach_final_prices(items: list[dict[str, Any]], current_tax: dict[str, Any]) -> None:
    for product in items:
        rate = Decimal(product["vat_rate"]) if current_tax["status"] == "responsible" else Decimal(0)
        product["final_price"] = str(
            (Decimal(product["sale_price"]) * (1 + rate / 100)).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
        )
        if current_tax["status"] == "pending":
            product["final_price"] = None


@router.get("/dashboard", response_class=HTMLResponse)
def render_adaptive_dashboard(
    request: Request,
    view_mode: Literal["personalized", "general"] | None = Query(default=None),
    inv_page: int | None = Query(default=None, ge=1),
    inv_q: str | None = Query(default=None),
    inv_cat: str | None = Query(default=None),
    inv_status: Literal["all", "out", "low", "ok"] = Query(default="all"),
    inv_sort: Literal[
        "stock_asc",
        "stock_desc",
        "sku_asc",
        "sku_desc",
        "name_asc",
        "name_desc",
        "category_asc",
        "price_desc",
        "price_asc",
        "margin_desc",
    ] = Query(default="stock_asc"),
    sales_page: int | None = Query(default=None, ge=1),
    sales_q: str | None = Query(default=None),
    sales_payment: Literal["all", "cash", "transfer", "card", "credit", "mixed"] = Query(default="all"),
    sales_status: Literal["all", "confirmed", "historical", "voided"] = Query(default="all"),
    sales_sort: Literal[
        "date_desc",
        "date_asc",
        "total_desc",
        "total_asc",
        "number_desc",
        "number_asc",
    ] = Query(default="date_desc"),
    ctx: tuple[User, Tenant] = Depends(get_current_context),
    db: Session = Depends(get_db),
):
    user, tenant = ctx
    view_setting = db.query(UserViewSetting).filter_by(user_id=user.id, tenant_id=tenant.id).first()
    if view_mode in ("personalized", "general"):
        resolved_mode: Literal["personalized", "general"] = view_mode
    elif view_setting and view_setting.view_mode == "general":
        resolved_mode = "general"
    else:
        resolved_mode = "personalized"

    profile = load_tenant_profile(db, tenant.id)
    layout_cfg = build_layout_config(profile, view_mode=resolved_mode)
    kpi_payload = get_tenant_kpis_payload(db=db, tenant_id=tenant.id, period_days=30)
    profitability_data = get_tenant_profitability_payload(db=db, tenant_id=tenant.id, period_days=30)
    current_tax = tax_profile(db, tenant.id)

    active_products_q = db.query(Product).filter_by(tenant_id=tenant.id, is_active=True)
    products = [
        serialize_product(p)
        for p in active_products_q.order_by(Product.stock_qty.asc(), Product.sku.asc()).all()
    ]
    _attach_final_prices(products, current_tax)

    home_inventory_products = [
        serialize_product(p)
        for p in active_products_q.order_by(Product.updated_at.desc(), Product.stock_qty.asc())
        .limit(25)
        .all()
    ]
    _attach_final_prices(home_inventory_products, current_tax)

    inv_q_clean = (inv_q or "").strip()
    inv_cat_clean = (inv_cat or "").strip()
    inventory_requested = (
        any(x is not None for x in (inv_page, inv_q))
        or (inv_cat_clean not in ("", "all"))
        or inv_status != "all"
        or inv_sort != "stock_asc"
    )
    inv_query = active_products_q
    if inv_q_clean:
        like_pat = f"%{inv_q_clean}%"
        inv_query = inv_query.filter(
            or_(
                Product.name.ilike(like_pat),
                Product.sku.ilike(like_pat),
                Product.category.ilike(like_pat),
            )
        )
    if inv_cat_clean and inv_cat_clean != "all":
        inv_query = inv_query.filter(Product.category == inv_cat_clean)
    if inv_status == "out":
        inv_query = inv_query.filter(Product.stock_qty <= 0)
    elif inv_status == "low":
        inv_query = inv_query.filter(Product.stock_qty > 0, Product.stock_qty <= Product.min_stock)
    elif inv_status == "ok":
        inv_query = inv_query.filter(Product.stock_qty > Product.min_stock)

    inv_sort_map = {
        "stock_asc": (Product.stock_qty.asc(), func.lower(Product.name).asc()),
        "stock_desc": (Product.stock_qty.desc(), func.lower(Product.name).asc()),
        "sku_asc": (Product.sku.asc(),),
        "sku_desc": (Product.sku.desc(),),
        "name_asc": (func.lower(Product.name).asc(), Product.sku.asc()),
        "name_desc": (func.lower(Product.name).desc(), Product.sku.asc()),
        "category_asc": (func.lower(Product.category).asc(), func.lower(Product.name).asc()),
        "price_desc": (Product.sale_price.desc(), func.lower(Product.name).asc()),
        "price_asc": (Product.sale_price.asc(), func.lower(Product.name).asc()),
        "margin_desc": (
            (Product.sale_price - Product.cost_price).desc(),
            func.lower(Product.name).asc(),
        ),
    }
    ordered_inv = inv_query.order_by(*inv_sort_map[inv_sort])
    page_size = 25
    inv_total = inv_query.count()
    inv_pages = max(1, (inv_total + page_size - 1) // page_size)
    resolved_inv_page = min(inv_page or 1, inv_pages)
    inv_offset = (resolved_inv_page - 1) * page_size
    inv_products = [serialize_product(p) for p in ordered_inv.offset(inv_offset).limit(page_size).all()]
    _attach_final_prices(inv_products, current_tax)
    inv_page_window = build_pagination_window(resolved_inv_page, inv_pages)
    inv_base_params: dict[str, Any] = {"view_mode": resolved_mode}
    if inv_q_clean:
        inv_base_params["inv_q"] = inv_q_clean
    if inv_cat_clean and inv_cat_clean != "all":
        inv_base_params["inv_cat"] = inv_cat_clean
    if inv_status != "all":
        inv_base_params["inv_status"] = inv_status
    if inv_sort != "stock_asc":
        inv_base_params["inv_sort"] = inv_sort
    inv_base_qs = urlencode(inv_base_params)

    inventory_categories = sorted(
        {str(p["category"]).strip() for p in products if str(p.get("category") or "").strip()}
    )
    health_source = [p for p in products if not p.get("is_training_data")] or products
    inv_out_count = sum(1 for p in health_source if Decimal(p["stock_qty"]) <= 0)
    inv_low_count = sum(
        1 for p in health_source if Decimal(0) < Decimal(p["stock_qty"]) <= Decimal(p["min_stock"])
    )
    inv_ok_count = sum(1 for p in health_source if Decimal(p["stock_qty"]) > Decimal(p["min_stock"]))
    inv_total_value = sum(
        (Decimal(p["stock_qty"]) * Decimal(p["cost_price"]) for p in health_source),
        Decimal("0.00"),
    ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    inventory_health = {
        "out_of_stock": inv_out_count,
        "low_stock": inv_low_count,
        "healthy": inv_ok_count,
        "total_active": len(health_source),
        "total_value_cop": str(inv_total_value),
    }

    tenant_sales = db.query(Sale).filter_by(tenant_id=tenant.id)
    sales_q_clean = (sales_q or "").strip()
    sales_requested = (
        any(x is not None for x in (sales_page, sales_q))
        or sales_payment != "all"
        or sales_status != "all"
        or sales_sort != "date_desc"
    )
    sales_query = tenant_sales
    if sales_q_clean:
        q_digits = sales_q_clean.lstrip("#").strip()
        like_sales = f"%{sales_q_clean}%"
        if q_digits.isdigit():
            sales_query = sales_query.filter(
                or_(
                    Sale.sale_number == int(q_digits),
                    Sale.customer_label.ilike(like_sales),
                    cast(Sale.sale_number, String).ilike(like_sales),
                )
            )
        else:
            sales_query = sales_query.filter(Sale.customer_label.ilike(like_sales))
    if sales_payment != "all":
        sales_query = sales_query.filter(Sale.payment_method == sales_payment)
    if sales_status == "voided":
        sales_query = sales_query.filter(Sale.status == "voided")
    elif sales_status == "historical":
        sales_query = sales_query.filter(Sale.status != "voided", Sale.source == "historical")
    elif sales_status == "confirmed":
        sales_query = sales_query.filter(Sale.status != "voided", Sale.source != "historical")

    sales_sort_map = {
        "date_desc": (Sale.occurred_at.desc(), Sale.sale_number.desc()),
        "date_asc": (Sale.occurred_at.asc(), Sale.sale_number.asc()),
        "total_desc": (Sale.total.desc(), Sale.sale_number.desc()),
        "total_asc": (Sale.total.asc(), Sale.sale_number.asc()),
        "number_desc": (Sale.sale_number.desc(),),
        "number_asc": (Sale.sale_number.asc(),),
    }
    ordered_sales = sales_query.order_by(*sales_sort_map[sales_sort])
    sales_total = sales_query.count()
    sales_pages = max(1, (sales_total + page_size - 1) // page_size)
    page = min(sales_page or 1, sales_pages)
    sales_offset = (page - 1) * page_size
    sales_history = [
        serialize_sale(sale) for sale in ordered_sales.offset(sales_offset).limit(page_size).all()
    ]
    sales_page_window = build_pagination_window(page, sales_pages)
    sales_base_params: dict[str, Any] = {"view_mode": resolved_mode}
    if sales_q_clean:
        sales_base_params["sales_q"] = sales_q_clean
    if sales_payment != "all":
        sales_base_params["sales_payment"] = sales_payment
    if sales_status != "all":
        sales_base_params["sales_status"] = sales_status
    if sales_sort != "date_desc":
        sales_base_params["sales_sort"] = sales_sort
    sales_base_qs = urlencode(sales_base_params)

    recent_sales = [
        serialize_sale(sale)
        for sale in tenant_sales.order_by(Sale.occurred_at.desc(), Sale.sale_number.desc())
        .limit(15)
        .all()
    ]
    recent_customer_labels = sorted(
        {
            label.strip()
            for (label,) in db.query(Sale.customer_label)
            .filter(
                Sale.tenant_id == tenant.id,
                Sale.customer_label.isnot(None),
                Sale.customer_label != "",
                Sale.customer_label != "Cliente Mostrador",
            )
            .distinct()
            .limit(30)
            .all()
            if label and label.strip()
        },
        key=str.casefold,
    )
    practice_skus = [
        sku
        for (sku,) in db.query(Product.sku).filter(
            Product.tenant_id == tenant.id, Product.sku.ilike("PRUEBA-%")
        )
    ]
    forecast_data = get_tenant_forecast_payload(
        db=db,
        tenant_id=tenant.id,
        metric="net_revenue",
        horizon=2,
        record_event=False,
    )

    all_sales = tenant_sales.all()
    all_items = db.query(SaleItem).filter(SaleItem.tenant_id == tenant.id).all()
    action_plan = compute_weekly_action_plan(
        products=products,
        sales=[
            {
                "id": s.id,
                "status": s.status,
                "occurred_at": s.occurred_at,
                "subtotal": s.subtotal,
                "discount_total": s.discount_total,
            }
            for s in all_sales
        ],
        sale_items=[
            {
                "sale_id": it.sale_id,
                "product_id": it.product_id,
                "quantity": it.quantity,
            }
            for it in all_items
        ],
        forecast_payload=forecast_data,
    )

    last_consent = (
        db.query(LegalConsent)
        .filter_by(tenant_id=tenant.id)
        .order_by(LegalConsent.accepted_at.desc())
        .first()
    )

    clean_trade_name = (tenant.trade_name or tenant.legal_name).replace("[DEMO-FDC125]", "").strip()
    clean_legal_name = tenant.legal_name.replace("[DEMO-FDC125]", "").strip()

    raw_auth = request.headers.get("authorization", "")
    if raw_auth.startswith("Bearer "):
        active_token = raw_auth.removeprefix("Bearer ").strip()
    else:
        active_token = request.cookies.get(SESSION_COOKIE, "")

    initial_section = (
        "section-sales"
        if sales_requested
        else ("section-inventory" if inventory_requested else "section-home")
    )
    dashboard_json = json.dumps(
        {
            "company_tax": tax_profile(db, tenant.id),
            "token": active_token,
            "initial_section": initial_section,
            "primary_focus": layout_cfg.get("primary_focus"),
            "density": layout_cfg.get("density"),
            "view_mode": resolved_mode,
            "onboarding_tour_completed": bool(tenant.onboarding_tour_completed),
            "tour_scope": tenant.id,
            "practice_skus": practice_skus,
            "mfa_enabled": bool(user.mfa_enabled),
            "products": products,
            "recent_sales": recent_sales,
            "kpis": kpi_payload.get("kpis", {}),
            "alerts_summary": kpi_payload.get("alerts_summary", {}),
            "forecast": forecast_data,
            "profitability": profitability_data,
            "action_plan": action_plan,
        },
        default=str,
    )

    templates = request.app.state.templates
    dashboard_json = (
        dashboard_json.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    )
    return templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context={
            "title": f"Dashboard · {clean_trade_name}",
            "tenant_name": f"{clean_legal_name} · {tenant.municipality}",
            "company_name": clean_trade_name,
            "current_user": user,
            "pilot": invitation(db, user, tenant, active_token),
            "company_tax": tax_profile(db, tenant.id),
            "layout_config": layout_cfg,
            "kpi_payload": kpi_payload,
            "profitability": profitability_data,
            "action_plan": action_plan,
            "onboarding_tour_completed": bool(tenant.onboarding_tour_completed),
            "products": products,
            "home_inventory_products": home_inventory_products,
            "inv_products": inv_products,
            "inv_page": resolved_inv_page,
            "inv_pages": inv_pages,
            "inv_offset": inv_offset,
            "inv_total": inv_total,
            "inv_page_window": inv_page_window,
            "inv_base_qs": inv_base_qs,
            "inv_filters": {
                "q": inv_q_clean,
                "cat": inv_cat_clean or "all",
                "status": inv_status,
                "sort": inv_sort,
            },
            "inventory_categories": inventory_categories,
            "inventory_requested": inventory_requested,
            "inventory_health": inventory_health,
            "recent_sales": recent_sales,
            "recent_customer_labels": recent_customer_labels,
            "sales_history": sales_history,
            "sales_requested": sales_requested,
            "sales_page": page,
            "sales_pages": sales_pages,
            "sales_offset": sales_offset,
            "sales_total": sales_total,
            "sales_page_window": sales_page_window,
            "sales_base_qs": sales_base_qs,
            "sales_filters": {
                "q": sales_q_clean,
                "payment": sales_payment,
                "status": sales_status,
                "sort": sales_sort,
            },
            "forecast_data": forecast_data,
            "dashboard_json": dashboard_json,
            "last_consent": last_consent,
            "root_path": request.scope.get("root_path", "").rstrip("/"),
        },
    )


@router.post("/api/onboarding/complete-tour")
def complete_onboarding_tour(
    payload: TourCompleteRequest,
    ctx: tuple[User, Tenant] = Depends(get_current_context),
    db: Session = Depends(get_db),
):
    _, tenant = ctx
    if payload.action == "purge_training":
        db.query(Tenant).filter_by(id=tenant.id).with_for_update().one()
        training_ids = [
            p.id for p in db.query(Product).filter_by(tenant_id=tenant.id, is_training_data=True)
        ]
        if training_ids:
            real_movement = (
                db.query(InventoryMovement)
                .filter(
                    InventoryMovement.tenant_id == tenant.id,
                    InventoryMovement.product_id.in_(training_ids),
                    InventoryMovement.is_training_data.is_(False),
                )
                .first()
            )
            real_line = (
                db.query(SaleItem)
                .join(Sale, Sale.id == SaleItem.sale_id)
                .filter(
                    SaleItem.tenant_id == tenant.id,
                    SaleItem.product_id.in_(training_ids),
                    Sale.is_training_data.is_(False),
                )
                .first()
            )
            if real_movement or real_line:
                raise HTTPException(
                    status_code=409,
                    detail="Hay operaciones reales relacionadas con productos de práctica. Se conservó toda la información; solicite revisión.",
                )
        training_sales = db.query(Sale).filter_by(tenant_id=tenant.id, is_training_data=True).all()
        t_sale_ids = [s.id for s in training_sales]
        if (
            t_sale_ids
            and db.query(SaleItem)
            .filter(
                SaleItem.tenant_id == tenant.id,
                SaleItem.sale_id.in_(t_sale_ids),
                ~SaleItem.product_id.in_(training_ids),
            )
            .first()
        ):
            raise HTTPException(
                status_code=409,
                detail="Una venta de práctica afecta inventario real. Se conservó toda la información; solicite revisión.",
            )
        if t_sale_ids:
            db.query(SaleTaxSnapshot).filter(
                SaleTaxSnapshot.tenant_id == tenant.id, SaleTaxSnapshot.sale_id.in_(t_sale_ids)
            ).delete(synchronize_session=False)
            db.query(SaleItem).filter(
                SaleItem.tenant_id == tenant.id, SaleItem.sale_id.in_(t_sale_ids)
            ).delete(synchronize_session=False)
        db.query(InventoryMovement).filter_by(tenant_id=tenant.id, is_training_data=True).delete(
            synchronize_session=False
        )
        if t_sale_ids:
            db.query(Sale).filter(Sale.tenant_id == tenant.id, Sale.id.in_(t_sale_ids)).delete(
                synchronize_session=False
            )
        db.query(Product).filter_by(tenant_id=tenant.id, is_training_data=True).delete(
            synchronize_session=False
        )
        tenant.onboarding_tour_completed = True
        db.commit()
        return {"status": "purged", "onboarding_tour_completed": True}

    # Conservar la práctica no la convierte en información comercial real.
    tenant.onboarding_tour_completed = True
    db.commit()
    return {"status": "kept", "onboarding_tour_completed": True}
