"""Captura y descarga privada de la encuesta del piloto."""

import csv
import io
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_context, get_db, get_superadmin_user
from app.core.models import Tenant, User
from app.core.pilot import CAMPAIGN, record, report

router = APIRouter()


class PilotForm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["submit", "decline"]
    consent: StrictBool = False
    answers: dict[str, Annotated[str, Field(max_length=350)]] = Field(
        default_factory=dict, max_length=10
    )


@router.post("/api/pilot/feedback", status_code=201)
def submit_feedback(
    payload: PilotForm,
    ctx: tuple[User, Tenant] = Depends(get_current_context),
    db: Session = Depends(get_db),
):
    user, tenant = ctx
    record(db, user, tenant, payload.action, payload.consent, payload.answers)
    return {"status": "saved"}


@router.get("/api/admin/pilot/feedback.csv")
def feedback_csv(
    _admin: User = Depends(get_superadmin_user),
    db: Session = Depends(get_db),
):
    data = report(db, details=True)
    if not data["available"]:
        raise HTTPException(403, "Aún no se alcanza el mínimo de empresas participantes.")
    output = io.StringIO(newline="")
    writer = csv.writer(output, delimiter=";", quoting=csv.QUOTE_ALL)
    writer.writerow(["Encuesta", "Pregunta", "Opción o comentario", "Frecuencia o valor indicado"])
    writer.writerow([CAMPAIGN, "Total de usuarios", "", data["count"]])
    writer.writerow([CAMPAIGN, "Empresas distintas", "", data["companies"]])
    for question, counts in data["groups"]:
        for option, total in counts:
            writer.writerow([CAMPAIGN, question, option, total])
    for question, entries in data["comments"]:
        for entry in entries:
            # Evitar que una hoja de cálculo interprete un comentario como una fórmula.
            writer.writerow([CAMPAIGN, question, "'" + entry, ""])
    return Response(
        content=output.getvalue().encode("utf-8-sig"),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="datapyme-experiencia-v1.csv"'},
    )
