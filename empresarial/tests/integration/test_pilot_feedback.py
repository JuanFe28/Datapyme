from concurrent.futures import ThreadPoolExecutor

from test_company_tax import account

from app.core.models import PilotAnswer, PilotReceipt, Tenant, User
from app.core.pilot import QUESTIONS

URL = "/api/pilot/feedback"
DOWNLOAD = "/api/admin/pilot/feedback.csv"


def valid():
    return {
        "action": "submit",
        "consent": True,
        "answers": {k: opts[0] for k, (_, opts) in QUESTIONS.items()} | {"reason": "Control de stock"},
    }


def admin(client):
    h = account(client, "audit-pilot@example.test")
    with client.app.state.Session() as db:
        user = db.query(User).filter_by(email="audit-pilot@example.test").one()
        user.role, user.tenant_id = "superadmin", None
        db.commit()
    return h


def test_pilot_requires_explicit_consent_and_proper_answers(client):
    assert client.post(URL, json=valid()).status_code == 401
    h = account(client)
    assert 'id="pilot-dialog"' in client.get("/dashboard", headers=h).text
    payload = valid()
    for data in (
        payload | {"consent": False},
        payload | {"consent": "yes"},
        payload | {"answers": {}},
        payload | {"answers": payload["answers"] | {"reason": "  ", "change": ""}},
        payload | {"user_id": "otro"},
        payload | {"action": "decline"},
        payload | {"answers": payload["answers"] | {"future": "Sí"}},
        payload | {"answers": payload["answers"] | {"ease": "0"}},
        payload | {"answers": payload["answers"] | {"price": "30.50"}},
        payload | {"answers": payload["answers"] | {"price": "-1500"}},
        payload | {"answers": payload["answers"] | {"change": "correo@example.test"}},
        payload | {"answers": payload["answers"] | {"change": "012 345 6789"}},
        payload | {"answers": payload["answers"] | {"reason": "a" * 351}},
    ):
        assert client.post(URL, headers=h, json=data).status_code == 422
    assert client.get(DOWNLOAD, headers=h).status_code == 403
    assert client.post(URL, headers=h, json={"action": "decline"}).status_code == 201
    assert 'id="pilot-dialog"' not in client.get("/dashboard", headers=h).text
    assert client.post(URL, headers=h, json=valid()).status_code == 409
    with client.app.state.Session() as db:
        assert db.query(PilotReceipt).count() == 1 and db.query(PilotAnswer).count() == 0


def test_survey_separates_participation_and_results_and_restricts_export(client):
    h = admin(client)
    assert client.post(URL, headers=h, json=valid()).status_code == 403
    for i in range(3):
        assert client.get(DOWNLOAD, headers=h).status_code == 403
        u = account(client, f"participant{i}@example.test")
        data = valid()
        data["answers"]["price"] = ["0", "45.000", "70000"][i]
        data["answers"]["change"] = "=1+1" if i == 0 else "<b>Más claro</b>"
        if i == 0:
            data["answers"]["reason"] = ""
        assert client.post(URL, headers=u, json=data).status_code == 201
        assert 'id="pilot-dialog"' not in client.get("/dashboard", headers=u).text
        assert client.get(DOWNLOAD, headers=u).status_code == 403
    with client.app.state.Session() as db:
        assert db.query(PilotAnswer).count() == 3
        assert not {"user_id", "tenant_id", "email", "created_at"} & set(
            PilotAnswer.__table__.columns.keys()
        )
    result = client.get(DOWNLOAD, headers=h)
    assert result.status_code == 200
    assert "'=1+1" in result.text and "@example" not in result.text
    assert '"Registrar una venta";"3"' in result.text
    assert '"Mediana en COP, incluido el cero";"45000"' in result.text
    admin_view = client.get("/admin/impacto", headers=h).text
    assert "3 respuestas" in admin_view and "&lt;b&gt;Más claro&lt;/b&gt;" in admin_view


def test_pilot_excludes_synthetic_accounts_and_respects_disable(client, monkeypatch):
    h = account(client)
    with client.app.state.Session() as db:
        tenant = db.query(Tenant).one()
        tenant_id = tenant.id
    for key, value in [("PILOT_FEEDBACK", "0"), ("PILOT_EXCLUDED_TENANTS", tenant_id)]:
        monkeypatch.setenv(key, value)
        assert client.post(URL, headers=h, json=valid()).status_code == 403
        assert 'id="pilot-dialog"' not in client.get("/dashboard", headers=h).text
        monkeypatch.delenv(key)
    with client.app.state.Session() as db:
        db.query(Tenant).one().legal_name = "[DEMO-FDC125] Demo"
        db.commit()
    assert client.post(URL, headers=h, json=valid()).status_code == 403
    assert 'id="pilot-dialog"' not in client.get("/dashboard", headers=h).text


def test_only_one_response_survives_double_submit(client):
    h = account(client)

    def submit(_):
        return client.post(URL, headers=h, json=valid()).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(submit, range(2))) == [201, 409]
    with client.app.state.Session() as db:
        assert db.query(PilotAnswer).count() == 1
        assert db.query(PilotReceipt).count() == 1
