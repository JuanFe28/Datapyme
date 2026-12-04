"""Puente de sincronización automático desde Datapyme Research Studio hacia Datapyme Empresarial."""

import csv
import io
import json
import os
import re
import secrets
import sqlite3
import unicodedata
import urllib.parse
from decimal import Decimal
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from sqlalchemy import create_engine, func, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.company_tax import normalize_tax_settings, tax_profile
from app.core.models import (
    CompanyTaxChange,
    CompanyUIPreference,
    Product,
    Sale,
    Tenant,
    User,
    UserViewSetting,
)
from app.core.provisioning_service import DENSITY_LABELS, FOCUS_LABELS
from app.core.security import hash_password
from app.telemetry.impact_service import is_demo_or_synthetic_tenant, normalize_real_subsector
from app.ui.ui_personalization_service import DiagnosisInput, compute_priority_weights

SUBSECTOR_MAP: dict[str, str] = {
    "Alimentos y bebidas": "Alimentos, Postres y Bebidas",
    "Ropa, calzado y accesorios": "Moda, Ropa y Accesorios",
    "Belleza y cuidado personal": "Belleza y Cuidado Personal",
    "Tecnología y electrónicos": "Tecnología y Electrónicos",
    "Ferretería y hogar": "Ferretería y Construcción",
    "Comercio mayorista no especializado": "Comercio Minorista General",
    "Otra actividad comercial": "Comercio Minorista General",
}

SIZE_MAP: dict[str, str] = {
    "Microempresa": "micro",
    "Pequeña": "pequena",
    "Mediana": "mediana",
}

# Los datos de participantes se leen únicamente de una fuente privada explícita.


def normalize_username(trade_name: str, fallback: str = "empresa") -> str:
    """Genera un nombre de usuario corto, único y sin espacios a partir del nombre comercial."""
    ascii_str = "".join(
        c for c in unicodedata.normalize("NFKD", trade_name or "") if not unicodedata.combining(c)
    )
    cleaned = re.sub(r"[^a-z0-9]", "", ascii_str.lower())
    return (cleaned or fallback)[:28]


def make_unique_username(db: Session, base_name: str, existing_user_id: str | None = None) -> str:
    """Garantiza unicidad de `users.username` agregando sufijo numérico solo si colisiona."""
    base = normalize_username(base_name)
    candidate = base
    suffix = 2
    while True:
        found = db.query(User).filter(User.username == candidate).first()
        if not found or (existing_user_id and found.id == existing_user_id):
            return candidate
        candidate = f"{base[:24]}{suffix}"
        suffix += 1


def extract_phone_and_email(detail: str, username: str) -> tuple[str | None, str]:
    """Extrae celular colombiano (10 dígitos) y correo electrónico desde contact.detail."""
    raw = (detail or "").strip()
    phone_match = re.search(r"\b(3\d{9})\b", re.sub(r"[^\d\s@A-Za-z._+-]", "", raw))
    phone = phone_match.group(1) if phone_match else None
    email_match = re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", raw)
    email = email_match.group(0).lower() if email_match else f"{username}@clientes.datapyme.co"
    return phone, email


def generate_temp_password() -> str:
    """Clave impredecible que se entrega una sola vez; solo se guarda su hash."""
    return secrets.token_urlsafe(24)


_RESEARCH_COMPLETE_SQL = """
SELECT c.id, c.name, c.city, c.size,
       COALESCE(cc.name, c.name), COALESCE(cc.detail, ''),
       r.data,
       COALESCE(c.vat_regime, 'por_confirmar'), COALESCE(c.vat_rate, '')
FROM companies c
JOIN responses r ON r.company_id = c.id
LEFT JOIN company_contacts cc ON cc.company_id = c.id
WHERE r.category = 'mercado' AND r.status = 'complete'
ORDER BY c.id ASC
"""

_RESEARCH_COMPLETE_SQL_LEGACY = """
SELECT c.id, c.name, c.city, c.size,
       COALESCE(cc.name, c.name), COALESCE(cc.detail, ''),
       r.data
FROM companies c
JOIN responses r ON r.company_id = c.id
LEFT JOIN company_contacts cc ON cc.company_id = c.id
WHERE r.category = 'mercado' AND r.status = 'complete'
ORDER BY c.id ASC
"""


def _map_research_vat(vat_regime: str | None, vat_rate: str | None) -> tuple[str, str, Decimal] | None:
    regime = str(vat_regime or "por_confirmar").strip().lower()
    rate_str = str(vat_rate or "").strip()
    if regime == "no_aplica":
        return "not_responsible", "none", Decimal("0.00")
    if regime == "general_todos":
        return normalize_tax_settings("responsible", "all_products", rate_str or "19.00")
    if regime == "algunos_productos":
        return normalize_tax_settings("responsible", "per_product", rate_str or "19.00")
    return None


def _normalize_research_rows(rows: list[tuple[Any, ...]]) -> list[dict[str, Any]]:
    results_by_id: dict[int, dict[str, Any]] = {}
    for row in rows:
        cid, name, city, size, owner_name, detail, raw_json = row[:7]
        vat_regime = row[7] if len(row) > 7 else "por_confirmar"
        vat_rate = row[8] if len(row) > 8 else ""
        clean_name = str(name or "").strip()
        if not clean_name or "[demo" in clean_name.lower() or "[qa" in clean_name.lower():
            continue
        cid_int = int(cid)
        detail_str = str(detail or "").strip()
        if cid_int in results_by_id:
            if not results_by_id[cid_int]["contact_detail"] and detail_str:
                results_by_id[cid_int]["contact_detail"] = detail_str
            continue
        if isinstance(raw_json, dict):
            ans = raw_json
        elif isinstance(raw_json, str) and raw_json.strip():
            ans = json.loads(raw_json)
        else:
            ans = {}
        clean_city = "Bucaramanga" if not city or "verificar" in str(city).lower() else str(city)
        results_by_id[cid_int] = {
            "research_company_id": cid_int,
            "trade_name": clean_name,
            "city": clean_city,
            "size": str(size or "Pequeña"),
            "owner_full_name": (str(owner_name or "").strip() or clean_name),
            "contact_detail": detail_str,
            "vat_regime": str(vat_regime or "por_confirmar").strip(),
            "vat_rate": str(vat_rate or "").strip(),
            "answers": ans,
        }
    return list(results_by_id.values())


def load_companies_from_research_sqlite(sqlite_path: str | Path) -> list[dict[str, Any]]:
    """Lee las empresas con encuesta `mercado` completa desde una BD SQLite de Research Studio."""
    path = Path(sqlite_path)
    if not path.exists():
        return []
    conn = sqlite3.connect(str(path))
    try:
        try:
            rows = conn.execute(_RESEARCH_COMPLETE_SQL).fetchall()
        except sqlite3.OperationalError:
            rows = conn.execute(_RESEARCH_COMPLETE_SQL_LEGACY).fetchall()
    finally:
        conn.close()
    return _normalize_research_rows(rows)


def load_companies_from_research_database(database_url: str) -> list[dict[str, Any]]:
    """Lee empresas completas directamente desde Research Studio (PostgreSQL o SQLite vía SQLAlchemy)."""
    url = (database_url or "").strip()
    if not url:
        return []
    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url.removeprefix("postgres://")
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url.removeprefix("postgresql://")

    connect_args = {"connect_timeout": 5} if url.startswith("postgresql") else {}
    engine = create_engine(url, pool_pre_ping=True, connect_args=connect_args)
    try:
        with engine.connect() as conn:
            try:
                rows = conn.execute(text(_RESEARCH_COMPLETE_SQL)).fetchall()
            except SQLAlchemyError:
                rows = conn.execute(text(_RESEARCH_COMPLETE_SQL_LEGACY)).fetchall()
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=502,
            detail="No se pudo conectar con la base de datos de Research Studio.",
        ) from exc
    finally:
        engine.dispose()
    return _normalize_research_rows([tuple(r) for r in rows])


def format_whatsapp_e164_co(phone: str | None) -> str | None:
    """Normaliza un celular colombiano al formato E.164 sin `+` para enlaces `wa.me`."""
    digits = re.sub(r"\D+", "", phone or "")
    if len(digits) == 10 and digits.startswith("3"):
        return f"57{digits}"
    if len(digits) == 12 and digits.startswith("573"):
        return digits
    return None


def build_whatsapp_url(phone: str | None, message: str) -> str | None:
    """Construye un enlace directo `https://wa.me/...` con el mensaje codificado."""
    e164 = format_whatsapp_e164_co(phone)
    if not e164:
        return None
    return f"https://wa.me/{e164}?text={urllib.parse.quote(message, safe='')}"


def _build_whatsapp_handoff(
    *,
    owner_full_name: str,
    trade_name: str,
    username: str,
    phone: str | None,
    email: str,
    temp_password: str,
    focus_label: str,
    density_label: str,
    access_url: str,
    video_url: str | None = None,
) -> str:
    login_link = f"{access_url.rstrip('/')}/login" if access_url else "/login"
    phone_note = f" (o tu celular {phone})" if phone else ""
    v_url = (
        video_url
        if video_url is not None
        else (os.getenv("VIDEO_GUIDE_INTRO_URL") or "").strip() or None
    )
    video_line = f"\nVideo guía rápido (1 min): {v_url}\n" if v_url else "\n"
    return (
        f"Hola {owner_full_name}, ¿cómo estás? Te saludamos el equipo de estudiantes de las "
        f"Unidades Tecnológicas de Santander (UTS) del proyecto Datapyme.\n\n"
        f"Hace poco nos colaboraste amablemente respondiendo la encuesta de estudio de mercado "
        f"para {trade_name}, y con base en tus respuestas ya dejamos lista tu cuenta privada y "
        f"gratuita en la plataforma Datapyme Empresarial para que puedas probarla en tu negocio "
        f"y apoyarnos con nuestro proyecto de grado.\n\n"
        f"Datos de ingreso para {trade_name}:\n"
        f"- Enlace: {login_link}\n"
        f"- Usuario corto: {username}{phone_note}\n"
        f"- Correo: {email}\n"
        f"- Contraseña temporal: {temp_password}\n"
        f"- Vista adaptada a tu negocio: {focus_label} (Densidad {density_label})\n\n"
        "Al entrar por primera vez, el sistema te pedirá crear tu propia contraseña y te guiará "
        "paso a paso en menos de 2 minutos."
        f"{video_line}"
        "Si tienes cualquier duda o necesitas ayuda para subir tus productos o tu Excel, "
        "nos puedes escribir por este mismo chat. ¡Muchas gracias por apoyarnos!"
    )


def build_whatsapp_followup(
    *,
    owner_full_name: str,
    trade_name: str,
    username: str,
    phone: str | None,
    access_url: str,
    video_url: str | None = None,
) -> str:
    """Construye el mensaje cordial de seguimiento para cuentas ya activadas sin reiniciar su clave."""
    login_link = f"{access_url.rstrip('/')}/login" if access_url else "/login"
    phone_note = f" (o tu celular {phone})" if phone else ""
    v_url = (
        video_url
        if video_url is not None
        else (os.getenv("VIDEO_GUIDE_INTRO_URL") or "").strip() or None
    )
    video_line = f"\nVideo guía rápido (1 min): {v_url}\n" if v_url else "\n"
    return (
        f"Hola {owner_full_name}, ¿cómo vas? Te saludamos nuevamente el equipo de estudiantes "
        f"de las Unidades Tecnológicas de Santander (UTS) del proyecto Datapyme.\n\n"
        f"Muchas gracias por haber activado la cuenta de {trade_name}. Vimos que ya completaste "
        "el ingreso inicial y queríamos invitarte a dar el siguiente paso probando la plataforma "
        "con tus primeros productos o ventas (puedes crearlos en segundos o subir tu archivo de Excel).\n\n"
        f"- Enlace de acceso: {login_link}\n"
        f"- Tu usuario: {username}{phone_note} (ingresas con la contraseña que ya creaste)\n"
        f"{video_line}"
        "Tu uso real es clave para validar nuestro proyecto de grado y además te sirve gratis "
        "para controlar inventario, ganancias y alertas de agotado. Si quieres que te ayudemos "
        "a cargar tu catálogo por aquí, solo avísanos. ¡Muchas gracias!"
    )


def sync_research_companies(
    db: Session,
    *,
    database_url: str | None = None,
    sqlite_path: str | Path | None = None,
    access_url: str = "",
) -> list[dict[str, Any]]:
    """Sincroniza desde Research Studio (PostgreSQL vía RESEARCH_DATABASE_URL o SQLite local)."""
    env_url = (os.getenv("RESEARCH_DATABASE_URL") or "").strip()
    if database_url and database_url.strip():
        source_rows = load_companies_from_research_database(database_url.strip())
    elif sqlite_path and Path(sqlite_path).exists():
        source_rows = load_companies_from_research_sqlite(sqlite_path)
    elif env_url:
        source_rows = load_companies_from_research_database(env_url)
    else:
        source_rows = []
    if not source_rows:
        raise HTTPException(
            status_code=409,
            detail="No hay una fuente privada de investigación con empresas completas. No se crearon cuentas.",
        )

    summary: list[dict[str, Any]] = []
    for item in source_rows:
        cid = int(item["research_company_id"])
        trade_name = str(item["trade_name"]).strip()
        owner_name = str(item.get("owner_full_name") or trade_name).strip()
        ans = item.get("answers") or {}

        raw_sub = str(ans.get("M05") or "Otra actividad comercial")
        subsector = normalize_real_subsector(SUBSECTOR_MAP.get(raw_sub, raw_sub), trade_name)
        size_code = SIZE_MAP.get(str(item.get("size") or "Pequeña"), "pequena")
        municipality = str(item.get("city") or "Bucaramanga").strip()

        diag_in = DiagnosisInput(
            M10=list(ans.get("M10") or []),
            M12=list(ans.get("M12") or []),
            M17=str(ans.get("M17") or ""),
            M07=list(ans.get("M07") or []),
            M08=list(ans.get("M08") or []),
            M13=str(ans.get("M13") or "No"),
            M15=list(ans.get("M15") or []),
        )
        profile = compute_priority_weights(diag_in)

        tenant = db.query(Tenant).filter_by(research_company_id=cid).first()
        if not tenant:
            tenant = db.query(Tenant).filter(Tenant.trade_name == trade_name).first()

        created = False
        if not tenant:
            created = True
            tenant = Tenant(
                legal_name=trade_name,
                trade_name=trade_name,
                subsector=subsector,
                size=size_code,
                municipality=municipality,
                research_company_id=cid,
                onboarding_tour_completed=False,
                research_stats_opt_in=False,
                status="active",
            )
            db.add(tenant)
            db.flush()
        else:
            tenant.research_company_id = cid
            tenant.subsector = subsector

        user = db.query(User).filter_by(tenant_id=tenant.id, role="owner").first()
        base_username = normalize_username(trade_name)
        phone, email = extract_phone_and_email(str(item.get("contact_detail") or ""), base_username)
        temp_password = generate_temp_password()

        if not user:
            unique_username = make_unique_username(db, base_username)
            if db.query(User).filter_by(email=email).first():
                email = f"{unique_username}@clientes.datapyme.co"
            if phone and db.query(User).filter_by(phone=phone).first():
                phone = None
            user = User(
                tenant_id=tenant.id,
                email=email,
                username=unique_username,
                phone=phone,
                full_name=owner_name,
                password_hash=hash_password(temp_password),
                role="owner",
                is_active=True,
                must_change_password=True,
                mfa_enabled=False,
            )
            db.add(user)
            db.flush()
        else:
            if not user.username:
                user.username = make_unique_username(db, base_username, existing_user_id=user.id)
            if phone and not user.phone and not db.query(User).filter_by(phone=phone).first():
                user.phone = phone

        pref = db.query(CompanyUIPreference).filter_by(tenant_id=tenant.id).first()
        weights_dict = {
            "weight_sales": profile.weight_sales,
            "weight_inventory": profile.weight_inventory,
            "weight_predictive": profile.weight_predictive,
        }
        if not pref:
            db.add(
                CompanyUIPreference(
                    tenant_id=tenant.id,
                    source="research_studio_sync",
                    diagnosis_answers=diag_in.to_dict(),
                    mapping_version=profile.mapping_version,
                    priority_weights=weights_dict,
                    weight_sales=Decimal(str(profile.weight_sales)),
                    weight_inventory=Decimal(str(profile.weight_inventory)),
                    weight_predictive=Decimal(str(profile.weight_predictive)),
                    primary_focus=profile.primary_focus,
                    secondary_focus=profile.secondary_focus,
                    preferred_chart_density=profile.preferred_chart_density,
                )
            )
        else:
            pref.diagnosis_answers = diag_in.to_dict()
            pref.priority_weights = weights_dict
            pref.weight_sales = Decimal(str(profile.weight_sales))
            pref.weight_inventory = Decimal(str(profile.weight_inventory))
            pref.weight_predictive = Decimal(str(profile.weight_predictive))
            pref.primary_focus = profile.primary_focus
            pref.secondary_focus = profile.secondary_focus
            pref.preferred_chart_density = profile.preferred_chart_density

        if not db.query(UserViewSetting).filter_by(user_id=user.id, tenant_id=tenant.id).first():
            db.add(UserViewSetting(user_id=user.id, tenant_id=tenant.id, view_mode="personalized"))

        mapped_vat = _map_research_vat(item.get("vat_regime"), item.get("vat_rate"))
        if mapped_vat and tax_profile(db, tenant.id)["revision"] == 0:
            tax_st, tax_scope, tax_rate = mapped_vat
            db.add(
                CompanyTaxChange(
                    tenant_id=tenant.id,
                    revision=1,
                    status=tax_st,
                    vat_scope=tax_scope,
                    default_vat_rate=tax_rate,
                    reason="Condición de IVA sincronizada desde Research Studio",
                    changed_by=user.id,
                )
            )

        focus_label = FOCUS_LABELS.get(profile.primary_focus, profile.primary_focus)
        density_label = DENSITY_LABELS.get(
            profile.preferred_chart_density, profile.preferred_chart_density
        )
        temp_disp = temp_password if created else "(No recuperable; solicite una nueva clave temporal)"
        summary.append(
            {
                "tenant_id": tenant.id,
                "user_id": user.id,
                "research_company_id": cid,
                "created_now": created,
                "trade_name": trade_name,
                "owner_full_name": user.full_name,
                "username": user.username,
                "phone": user.phone or "",
                "email": user.email,
                "temporary_password": temp_disp,
                "must_change_password": bool(user.must_change_password),
                "mfa_enabled": bool(user.mfa_enabled),
                "primary_focus": profile.primary_focus,
                "primary_focus_label": focus_label,
                "density": profile.preferred_chart_density,
                "density_label": density_label,
                "whatsapp_handoff_text": _build_whatsapp_handoff(
                    owner_full_name=user.full_name,
                    trade_name=trade_name,
                    username=user.username or base_username,
                    phone=user.phone,
                    email=user.email,
                    temp_password=temp_disp,
                    focus_label=focus_label,
                    density_label=density_label,
                    access_url=access_url,
                ),
            }
        )

    db.commit()
    return summary


def list_real_client_credentials(
    db: Session,
    access_url: str = "",
) -> list[dict[str, Any]]:
    """Lista todas las empresas reales (no demos) para gestión de entrega, adopción y soporte MFA."""
    tenants = [
        t
        for t in db.query(Tenant)
        .order_by(Tenant.research_company_id.asc().nullslast(), Tenant.created_at.asc())
        .all()
        if not is_demo_or_synthetic_tenant(db, t)
    ]
    prod_counts = {
        tid: int(cnt)
        for tid, cnt in db.query(Product.tenant_id, func.count(Product.id))
        .filter(Product.is_training_data.is_(False))
        .group_by(Product.tenant_id)
        .all()
    }
    sale_counts = {
        tid: int(cnt)
        for tid, cnt in db.query(Sale.tenant_id, func.count(Sale.id))
        .filter(Sale.is_training_data.is_(False))
        .group_by(Sale.tenant_id)
        .all()
    }
    rows: list[dict[str, Any]] = []
    for tenant in tenants:
        user = db.query(User).filter_by(tenant_id=tenant.id, role="owner").first()
        if not user:
            continue
        pref = db.query(CompanyUIPreference).filter_by(tenant_id=tenant.id).first()
        focus = pref.primary_focus if pref else "balanced"
        density = pref.preferred_chart_density if pref else "standard"
        focus_label = FOCUS_LABELS.get(focus, focus)
        density_label = DENSITY_LABELS.get(density, density)

        trade_name = tenant.trade_name or tenant.legal_name
        username = user.username or normalize_username(trade_name)
        products_count = prod_counts.get(tenant.id, 0)
        sales_count = sale_counts.get(tenant.id, 0)

        if user.must_change_password:
            adoption_status = "pending_login"
        elif products_count > 0 or sales_count > 0:
            adoption_status = "active_with_data"
        else:
            adoption_status = "activated_no_data"

        if tenant.research_company_id and user.must_change_password:
            temp_disp = "(No recuperable; solicite una nueva clave temporal)"
        elif user.must_change_password:
            temp_disp = "(Definida al provisionar)"
        else:
            temp_disp = "(Ya activada por cliente)"

        if user.must_change_password:
            wa_text = _build_whatsapp_handoff(
                owner_full_name=user.full_name,
                trade_name=trade_name,
                username=username,
                phone=user.phone,
                email=user.email,
                temp_password=temp_disp,
                focus_label=focus_label,
                density_label=density_label,
                access_url=access_url,
            )
        else:
            wa_text = build_whatsapp_followup(
                owner_full_name=user.full_name,
                trade_name=trade_name,
                username=username,
                phone=user.phone,
                access_url=access_url,
            )

        t_prof = tax_profile(db, tenant.id)
        t_status = t_prof["status"]
        t_scope = t_prof["vat_scope"]
        t_rate = t_prof["default_vat_rate"]
        if t_status == "not_responsible":
            tax_label = "Sin IVA"
        elif t_status == "responsible" and t_scope == "all_products":
            tax_label = f"IVA General {round(float(t_rate))}%"
        elif t_status == "responsible":
            tax_label = "IVA Mixto"
        else:
            tax_label = "IVA pendiente"

        wa_phone = format_whatsapp_e164_co(user.phone)
        rows.append(
            {
                "tenant_id": tenant.id,
                "user_id": user.id,
                "research_company_id": tenant.research_company_id,
                "trade_name": trade_name,
                "owner_full_name": user.full_name,
                "username": user.username or "",
                "phone": user.phone or "",
                "wa_phone": wa_phone or "",
                "has_whatsapp_phone": bool(wa_phone),
                "email": user.email,
                "temporary_password": temp_disp,
                "must_change_password": bool(user.must_change_password),
                "mfa_enabled": bool(user.mfa_enabled),
                "products_count": products_count,
                "sales_count": sales_count,
                "adoption_status": adoption_status,
                "tax_status": t_status,
                "vat_scope": t_scope,
                "default_vat_rate": t_rate,
                "tax_label": tax_label,
                "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
                "primary_focus": focus,
                "primary_focus_label": focus_label,
                "density": density,
                "density_label": density_label,
                "whatsapp_handoff_text": wa_text,
                "whatsapp_url": build_whatsapp_url(user.phone, wa_text),
            }
        )
    return rows


def build_credentials_report_csv(rows: list[dict[str, Any]]) -> str:
    """Exporta reporte CSV de credenciales de entrega para el equipo investigador."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "ID Research Studio",
            "Empresa",
            "Propietario",
            "Usuario Corto",
            "Celular",
            "Correo",
            "Clave Temporal",
            "Primer Ingreso Pendiente",
            "MFA Activo",
            "Enfoque UI",
            "Densidad",
        ]
    )
    for r in rows:
        writer.writerow(
            [
                r.get("research_company_id") or "",
                r["trade_name"],
                r["owner_full_name"],
                r["username"],
                r["phone"],
                r["email"],
                r["temporary_password"],
                "Sí" if r["must_change_password"] else "No",
                "Sí" if r["mfa_enabled"] else "No",
                r["primary_focus"],
                r["density"],
            ]
        )
    return buf.getvalue()
