"""Encuesta voluntaria posterior al uso. Los recibos y el contenido se guardan por separado."""

import os
import re
from collections import Counter
from statistics import median

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.models import PilotAnswer, PilotReceipt, Tenant, User
from app.core.security import sha256_hex
from app.telemetry.impact_service import is_demo_or_synthetic_tenant

CAMPAIGN = "experiencia-v1"
MIN_COMPANIES = 3
QUESTIONS = {
    "task": (
        "¿Qué intentaste hacer en Datapyme?",
        [
            "Registrar una venta",
            "Cargar productos",
            "Consultar o ajustar existencias",
            "Consultar ventas",
            "Leer una gráfica",
            "Revisar una proyección",
            "Otra tarea",
        ],
    ),
    "assistance": (
        "¿Cómo te fue con esa tarea?",
        [
            "La terminé sin ayuda",
            "La terminé con ayuda",
            "La hice en parte",
            "No logré terminarla",
            "Otra persona la hizo y yo observé",
        ],
    ),
    "context": (
        "¿Con qué datos hicieron la prueba?",
        [
            "Del negocio",
            "De práctica",
            "Ambos",
            "No sé",
        ],
    ),
    "ease": (
        "¿Qué tan fácil fue usar Datapyme?",
        [
            "1 · Muy difícil",
            "2 · Difícil",
            "3 · Regular",
            "4 · Fácil",
            "5 · Muy fácil",
            "No puedo valorar",
        ],
    ),
    "useful": (
        "¿Qué tan útil te resultó para el negocio?",
        [
            "1 · Nada útil",
            "2 · Poco útil",
            "3 · Regular",
            "4 · Útil",
            "5 · Muy útil",
            "No puedo valorar",
        ],
    ),
    "priority": (
        "¿Qué te resultó más útil?",
        [
            "Ventas",
            "Inventario",
            "Gráficas",
            "Proyecciones",
            "Otra función",
            "Nada aún",
        ],
    ),
    "again": ("¿Volverías a usar Datapyme?", ["Sí", "Tal vez", "No"]),
}
COMMENTS = {
    "reason": "¿Qué te sirvió o qué te costó hacer?",
    "change": "Si pudieras cambiar una cosa, ¿cuál sería?",
}


def eligible(db: Session, tenant: Tenant) -> bool:
    excluded = os.getenv("PILOT_EXCLUDED_TENANTS", "").split(",")
    return (
        os.getenv("PILOT_FEEDBACK", "1") != "0"
        and tenant.id not in {value.strip() for value in excluded}
        and not is_demo_or_synthetic_tenant(db, tenant)
    )


def invitation(db: Session, user: User, tenant: Tenant, token: str) -> dict | None:
    if not eligible(db, tenant) or db.get(PilotReceipt, (CAMPAIGN, user.id)):
        return None
    return {
        "questions": QUESTIONS,
        "comments": COMMENTS,
        "key": sha256_hex(f"{CAMPAIGN}:later:{token}")[:24],
    }


def validate_answers(values: dict[str, str]) -> dict[str, str]:
    if set(values) - QUESTIONS.keys() - COMMENTS.keys() - {"price"}:
        raise HTTPException(422, "Hay campos que no corresponden a esta encuesta.")
    clean = {}
    for key, (label, options) in QUESTIONS.items():
        value = values.get(key)
        if value not in options:
            raise HTTPException(422, f"Selecciona una opción. {label}")
        clean[key] = value
    price = values.get("price", "").strip()
    if price:
        if (
            not re.fullmatch(r"[0-9]{1,7}|[0-9]{1,3}(?:\.[0-9]{3}){1,2}", price)
            or len(price.replace(".", "")) > 7
        ):
            raise HTTPException(422, "Indica un valor mensual en pesos enteros o deja el campo vacío.")
        clean["price"] = str(int(price.replace(".", "")))
    for key in COMMENTS:
        value = " ".join(values.get(key, "").split())
        if not value:
            continue
        if len(value) > 350 or re.search(
            r"@|https?://|www\.|(?:\d[\s().+-]*){7}|[\x00-\x1f]", value, re.IGNORECASE
        ):
            raise HTTPException(
                422, "Revisa los comentarios. Evita contactos, enlaces y números largos."
            )
        clean[key] = value
    if not any(clean.get(key) for key in COMMENTS):
        raise HTTPException(422, "Cuéntanos qué te sirvió, qué te costó o qué cambiarías.")
    return clean


def record(
    db: Session, user: User, tenant: Tenant, action: str, consent: bool, answers: dict[str, str]
) -> None:
    if not eligible(db, tenant):
        raise HTTPException(403, "La encuesta no está disponible para esta cuenta.")
    if action == "submit":
        if not consent:
            raise HTTPException(422, "Confirma que deseas participar antes de enviar.")
        clean = validate_answers(answers)
        db.add(PilotAnswer(campaign=CAMPAIGN, answers=clean, consent=consent))
    elif action != "decline" or consent or answers:
        raise HTTPException(422, "Para no participar no se necesitan respuestas.")
    # La clave compuesta impide duplicados incluso si dos pestañas envían a la vez.
    db.add(
        PilotReceipt(
            campaign=CAMPAIGN, user_id=user.id, tenant_id=tenant.id, participated=action == "submit"
        )
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if db.get(PilotReceipt, (CAMPAIGN, user.id)):
            raise HTTPException(409, "Ya registramos tu decisión para esta encuesta.") from None
        raise


def report(db: Session, *, details: bool = False) -> dict:
    """Agrupar por pregunta, sin vincular comentarios entre sí ni a cuentas."""
    count, companies = (
        db.query(func.count(PilotReceipt.user_id), func.count(func.distinct(PilotReceipt.tenant_id)))
        .filter_by(campaign=CAMPAIGN, participated=True)
        .one()
    )
    result = {
        "count": count,
        "companies": companies,
        "minimum": MIN_COMPANIES,
        "available": companies >= MIN_COMPANIES,
        "groups": [],
        "comments": [],
    }
    if not details or not result["available"]:
        return result
    entries = [r.answers for r in db.query(PilotAnswer).filter_by(campaign=CAMPAIGN, consent=True)]
    for key, (label, options) in QUESTIONS.items():
        counts = Counter(item[key] for item in entries)
        result["groups"].append((label, [(option, counts[option]) for option in options]))
    prices = [int(item["price"]) for item in entries if "price" in item]
    price_rows = [("Con valor declarado", len(prices)), ("Sin dato", len(entries) - len(prices))]
    if len(prices) >= MIN_COMPANIES:
        price_rows.append(("Mediana en COP, incluido el cero", median(prices)))
    result["groups"].append(("Pago mensual hipotético por usuario", price_rows))
    for key, label in COMMENTS.items():
        result["comments"].append((label, sorted(item[key] for item in entries if key in item)))
    return result
