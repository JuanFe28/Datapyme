"""Tests de Integración para Privacidad en Login, Activación en Vivo e Importador Unificado Excel."""

import io
import json
from decimal import Decimal
from pathlib import Path

import openpyxl
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.models import User
from app.core.security import hash_password
from app.imports.smart_excel_mapper import analyze_unified_workbook, inspect_workbook
from app.main import create_app


def _build_multi_sheet_excel() -> bytes:
    wb = openpyxl.Workbook()
    ws_prod = wb.active
    ws_prod.title = "Inventario"
    ws_prod.append(["Código", "Producto", "Categoría", "Costo", "Precio", "Stock"])
    ws_prod.append(["CAF-01", "Café Especial 500g", "Bebidas", "$ 12.000", "$ 22.000", 15])
    ws_prod.append(["PAN-02", "Panela Pulverizada", "Endulzantes", "$ 4.000", "$ 7.500", 20])

    ws_sales = wb.create_sheet("Ventas")
    ws_sales.append(
        ["Factura", "Fecha", "Producto", "Cantidad Vendida", "Precio Venta", "Cliente", "Medio Pago"]
    )
    ws_sales.append(
        ["F-101", "2026-10-15", "Café Especial 500g", 2, 22000, "María Pérez", "Transferencia"]
    )
    ws_sales.append(["F-102", "2026-10-18", "Panela Pulverizada", 3, 7500, "Carlos Ruiz", "Efectivo"])

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_login_privacy_placeholder_and_subtitle(client):
    resp = client.get("/login")
    assert resp.status_code == 200
    assert "vafelsweet" not in resp.text
    assert "3052621817" not in resp.text
    assert "Entorno de validación" not in resp.text
    assert "Ej. micomercio, 3001234567 o gerencia@miempresa.co" in resp.text
    assert "Gestión comercial, inventarios y rentabilidad para PyMEs" in resp.text


def test_activation_password_complexity_and_both_consents_required(tmp_path):
    db_url = f"sqlite:///{(tmp_path / 'act_ux.db').as_posix()}"
    app = create_app(db_url, testing=True)
    with TestClient(app) as client:
        engine = create_engine(db_url)
        with sessionmaker(bind=engine, expire_on_commit=False)() as db:
            db.add(
                User(
                    tenant_id=None,
                    email="admin.qa@example.test",
                    full_name="Admin QA",
                    password_hash=hash_password("SuperAdmin2026!"),
                    role="superadmin",
                    is_active=True,
                    must_change_password=False,
                )
            )
            db.commit()
        engine.dispose()

        sa = client.post(
            "/api/auth/login", json={"email": "admin.qa@example.test", "password": "SuperAdmin2026!"}
        ).json()
        prov = client.post(
            "/api/admin/tenants/provision",
            headers={"Authorization": f"Bearer {sa['access_token']}"},
            json={
                "trade_name": "Comercio UX Test",
                "owner_full_name": "Owner UX",
                "email": "ux.owner@example.test",
                "temporary_password": "TempPass2026!!",
            },
        )
        assert prov.status_code == 201

        r_login = client.post(
            "/login",
            data={"email": "ux.owner@example.test", "password": "TempPass2026!!"},
            follow_redirects=False,
        )
        assert r_login.status_code == 303 and r_login.headers["location"].endswith(
            "/auth/activar-cuenta"
        )

        page = client.get("/auth/activar-cuenta")
        assert page.status_code == 200
        assert "Blindaje contra accesos no autorizados (Recomendado)" in page.text
        assert "Nivel de seguridad: Alta protección" in page.text
        assert 'id="password-checklist"' in page.text
        assert 'id="btn-activate-submit"' in page.text and "disabled" in page.text

        # Contraseña sin símbolo especial -> rechazada con 422
        weak = client.post(
            "/auth/activar-cuenta",
            data={
                "password": "ClaveSinSimbolo123",
                "confirm_password": "ClaveSinSimbolo123",
                "accept_data_policy": "true",
                "accept_aggregate_stats": "true",
            },
        )
        assert weak.status_code == 422

        # Falta el segundo checkbox obligatorio -> rechazada con 422
        missing_stats = client.post(
            "/auth/activar-cuenta",
            data={
                "password": "ClaveSegura2026!",
                "confirm_password": "ClaveSegura2026!",
                "accept_data_policy": "true",
            },
        )
        assert missing_stats.status_code == 422

        # Todos los requisitos y ambos checkboxes marcados -> activa y entra al dashboard
        ok = client.post(
            "/auth/activar-cuenta",
            data={
                "password": "ClaveSegura2026!",
                "confirm_password": "ClaveSegura2026!",
                "accept_data_policy": "true",
                "accept_aggregate_stats": "true",
            },
            follow_redirects=False,
        )
        assert ok.status_code == 303 and ok.headers["location"].endswith("/dashboard")


def test_unified_excel_analyzer_and_endpoint_preview_commit(client):
    raw_xlsx = _build_multi_sheet_excel()
    analysis = analyze_unified_workbook("negocio_completo.xlsx", raw_xlsx)
    assert analysis["products_count"] == 2
    assert analysis["sales_count"] == 2
    assert "Se encontraron 2 productos y 2 ventas registradas" in analysis["summary_text"]

    reg = client.post(
        "/api/auth/register",
        json={
            "legal_name": "Tienda Unificada QA",
            "subsector": "minimercado",
            "email": "unificada@example.test",
            "tax_status": "not_responsible",
            "full_name": "Usuario QA",
            "password": "ClaveUnificada2026!",
            "accept_data_policy": True,
            "accept_terms_mvp": True,
            "diagnosis": {"M10": [], "M12": [], "M17": "Ventas"},
        },
    )
    assert reg.status_code == 201
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    prev = client.post(
        "/api/imports/unified?mode=preview",
        headers=headers,
        files={
            "file": (
                "negocio_completo.xlsx",
                raw_xlsx,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert prev.status_code == 200
    assert prev.json()["products_count"] == 2
    assert prev.json()["sales_count"] == 2
    assert client.get("/api/products", headers=headers).json() == []

    commit = client.post(
        "/api/imports/unified?mode=commit",
        headers=headers,
        files={
            "file": (
                "negocio_completo.xlsx",
                raw_xlsx,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert commit.status_code == 201, commit.text
    assert commit.json()["products_created"] == 2
    assert commit.json()["sales_created"] == 2

    prods = client.get("/api/products", headers=headers).json()
    sales = client.get("/api/sales", headers=headers).json()
    assert len(prods) == 2
    assert len(sales) == 2
    assert all(Decimal(p["stock_qty"]) >= Decimal("0.000") for p in prods)


def _build_four_sheet_real_flow_workbook() -> bytes:
    """Replica fiel de libros PyME de 4 hojas con tabla lateral, gastos y combos en celdas."""
    wb = openpyxl.Workbook()
    ws_dash = wb.active
    ws_dash.title = "Dashboard"
    ws_dash.append(["RESUMEN EJECUTIVO", "VALOR"])
    ws_dash.append(["VENTAS TOTALES", 500000])

    ws_inv = wb.create_sheet("VAFEL_INVERSION")
    ws_inv.append(["CONCEPTO", "MONTO"])
    ws_inv.append(["Horno Industrial", 1200000])

    ws_flow = wb.create_sheet("VAFEL_FLUJO")
    ws_flow.append([])
    ws_flow.append([None, "CONTROL DE VENTAS DIARIAS"])
    ws_flow.append(
        [None, "FECHA", "PRODUCTO", "MÉTODO PAGO", "VALOR", None, None, "RESUMEN FLUJO", "TOTAL"]
    )
    rows_flow = [
        [None, "2026-10-01", "Clásico x1", "Efectivo", 12900, None, None, "Efectivo", 100000],
        [None, "2026-10-01", "Clasico x2", "Transferencia", 25800, None, None, "Transferencia", 90000],
        [None, "2026-10-02", "Bite x2", "Efectivo", 9800],
        [None, "2026-10-02", "Mini x1", "Nequi", 8900],
        [None, "2026-10-03", "Supremo x1", "Daviplata", 17900],
        [None, "2026-10-03", "Adicional", "Efectivo", 1000],
        [None, "2026-10-04", "Supreme x1 Mini x1", "Efectivo", 26800],
        [None, "2026-10-04", "Bite x3 Clasicox1", "Transferencia", 27600],
        [None, "2026-10-05", "Clasico y Bite x2", "Efectivo", 22700],
        [None, "2026-10-05", "Clásico y Mini", "Transferencia", 21800],
        # Filas administrativas/resumen que deben excluirse por completo
        [None, "2026-10-05", "Pago Vale", "Efectivo", 50000],
        [None, "2026-10-05", "Pasaje", "Efectivo", 8000],
        [None, "2026-10-06", "TOTAL", "", 175200],
    ]
    for r in rows_flow:
        ws_flow.append(r)

    ws_gas = wb.create_sheet("VAFEL_GASTOS")
    ws_gas.append(["CONCEPTO", "VALOR"])
    ws_gas.append(["Harina y leche", 95000])

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_real_four_sheet_combo_dedup_overrides_and_sales_commit(client):
    raw = _build_four_sheet_real_flow_workbook()

    ins = inspect_workbook("flujo_real.xlsx", raw)
    assert ins["selected_sheet"] == "VAFEL_FLUJO"
    assert ins["sheet_kind"] == "sales"
    assert ins["columns"] == ["FECHA", "PRODUCTO", "MÉTODO PAGO", "VALOR"]
    assert ins["sales_mapping"] == {
        "occurred_at": "FECHA",
        "product": "PRODUCTO",
        "payment_method": "MÉTODO PAGO",
        "total": "VALOR",
    }

    analysis = analyze_unified_workbook("flujo_real.xlsx", raw)
    names = sorted(p["name"] for p in analysis["products"])
    assert names == ["Adicional", "Bite", "Clásico", "Mini", "Supreme"]
    assert analysis["products_count"] == 5
    assert analysis["sales_count"] == 10
    assert analysis["total_sales_cop"] == "175200.00"

    # Si el libro real de pruebas local existe en disco, validar cifras exactas de negocio
    real_local = Path(r"C:\Users\juanf\Downloads\VAFEL (3).xlsx")
    if real_local.exists():
        real_analysis = analyze_unified_workbook(real_local.name, real_local.read_bytes())
        assert real_analysis["products_count"] == 5
        assert real_analysis["sales_count"] == 86
        assert real_analysis["total_sales_cop"] == "1411700.00"
        assert sorted(p["name"] for p in real_analysis["products"]) == [
            "Adicional",
            "Bite",
            "Clásico",
            "Mini",
            "Supreme",
        ]

    # Registrar negocio limpio y confirmar commit con overrides de costo y stock actual
    reg = client.post(
        "/api/auth/register",
        json={
            "legal_name": "Comercio Combos Real",
            "subsector": "minimercado",
            "email": "combos.qa@example.test",
            "tax_status": "not_responsible",
            "full_name": "Propietario Combos",
            "password": "ClaveCombos2026!",
            "accept_data_policy": True,
            "accept_terms_mvp": True,
            "diagnosis": {"M10": [], "M12": [], "M17": "Ventas"},
        },
    )
    assert reg.status_code == 201
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    sku_clasico = next(p["sku"] for p in analysis["products"] if p["name"] == "Clásico")
    sku_bite = next(p["sku"] for p in analysis["products"] if p["name"] == "Bite")
    overrides = {
        sku_clasico: {"cost_price": "4500", "current_stock": "28"},
        sku_bite: {"cost_price": "1800", "current_stock": "40"},
    }
    commit = client.post(
        "/api/imports/unified?mode=commit",
        headers=headers,
        data={"product_overrides": json.dumps(overrides)},
        files={
            "file": (
                "flujo_real.xlsx",
                raw,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert commit.status_code == 201, commit.text
    assert commit.json()["products_created"] == 5
    assert commit.json()["sales_created"] == 10

    prods = client.get("/api/products", headers=headers).json()
    by_name = {p["name"]: p for p in prods}
    assert Decimal(by_name["Clásico"]["cost_price"]) == Decimal("4500.00")
    assert Decimal(by_name["Clásico"]["stock_qty"]) == Decimal("28.000")
    assert Decimal(by_name["Bite"]["cost_price"]) == Decimal("1800.00")
    assert Decimal(by_name["Bite"]["stock_qty"]) == Decimal("40.000")

    sales = client.get("/api/sales", headers=headers).json()
    assert len(sales) == 10
    total_saved = sum(Decimal(s["total"]) for s in sales)
    assert total_saved == Decimal("175200.00")
    assert any(len(s["items"]) == 2 for s in sales)


def test_unified_seven_col_remaining_stock_and_sale_price_overrides(tmp_path):
    """
    Verifica preview y commit con columnas Cantidad | Articulo | Valor compra | Venta | Ganancia | Ventas | stock,
    asegurando stock final exacto tras registrar ventas y aplicacion de overrides en sale_price/cost_price/stock.
    """
    db_url = f"sqlite:///{(tmp_path / 'seven_col_overrides.db').as_posix()}"
    app = create_app(database_url=db_url, testing=True)
    with TestClient(app) as client:
        reg = client.post(
            "/api/auth/register",
            json={
                "legal_name": "Comercio Inventario Ventas QA",
                "subsector": "minimercado",
                "email": "sevencol.qa@example.test",
                "tax_status": "not_responsible",
                "full_name": "Admin Prueba",
                "password": "ClaveSieteCol2026!",
                "accept_data_policy": True,
                "accept_terms_mvp": True,
                "diagnosis": {"M10": [], "M12": [], "M17": "Inventario"},
            },
        )
        assert reg.status_code == 201
        headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Inventario"
        ws.append(
            [
                "Cantidad\xa0",
                "Articulo\xa0",
                "Valor\xa0\ncompra",
                "Venta",
                "Ganancia",
                "Ventas",
                "stock",
            ]
        )
        # Stock restante = 1, Ventas = 5 => apertura automatica en BD = 6 para quedar en stock final = 1
        ws.append([6, "Mascarilla Facial", 4000, 9000, 25000, 5, 1])
        # Filas repetidas por unidad: 1 vendida + 1 disponible
        ws.append([1, "Cargador Tipo C", 18000, 35000, 17000, 1, 0])
        ws.append([1, "Cargador Tipo C", 18000, 35000, 0, 0, 1])

        buf = io.BytesIO()
        wb.save(buf)
        raw = buf.getvalue()

        preview = client.post(
            "/api/imports/unified?mode=preview",
            headers=headers,
            files={
                "file": (
                    "inventario_siete_col.xlsx",
                    raw,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
        assert preview.status_code == 200, preview.text
        pdata = preview.json()
        assert pdata["products_count"] == 2
        assert pdata["sales_count"] == 2
        by_name_prev = {p["name"]: p for p in pdata["products"]}
        assert Decimal(by_name_prev["Mascarilla Facial"]["cost_price"]) == Decimal("4000.00")
        assert Decimal(by_name_prev["Mascarilla Facial"]["sale_price"]) == Decimal("9000.00")
        assert Decimal(by_name_prev["Mascarilla Facial"]["initial_stock"]) == Decimal("1.000")

        sku_cargador = by_name_prev["Cargador Tipo C"]["sku"]
        sku_masc = by_name_prev["Mascarilla Facial"]["sku"]
        overrides = {
            sku_cargador: {"sale_price": "38000", "cost_price": "17500", "current_stock": "3"},
            sku_masc: {"sale_price": "9500"},
        }
        commit = client.post(
            "/api/imports/unified?mode=commit",
            headers=headers,
            data={"product_overrides": json.dumps(overrides)},
            files={
                "file": (
                    "inventario_siete_col.xlsx",
                    raw,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
        assert commit.status_code == 201, commit.text
        assert commit.json()["products_created"] == 2
        assert commit.json()["sales_created"] == 2

        prods = client.get("/api/products", headers=headers).json()
        by_name = {p["name"]: p for p in prods}
        assert Decimal(by_name["Mascarilla Facial"]["cost_price"]) == Decimal("4000.00")
        assert Decimal(by_name["Mascarilla Facial"]["sale_price"]) == Decimal("9500.00")
        assert Decimal(by_name["Mascarilla Facial"]["stock_qty"]) == Decimal("1.000")

        assert Decimal(by_name["Cargador Tipo C"]["cost_price"]) == Decimal("17500.00")
        assert Decimal(by_name["Cargador Tipo C"]["sale_price"]) == Decimal("38000.00")
        assert Decimal(by_name["Cargador Tipo C"]["stock_qty"]) == Decimal("3.000")

        sales = client.get("/api/sales", headers=headers).json()
        assert len(sales) == 2

    check_engine = create_engine(db_url, connect_args={"check_same_thread": False})
    SessionLocal = sessionmaker(bind=check_engine, autoflush=False, autocommit=False)
    with SessionLocal() as s:
        from app.core.models import InventoryMovement

        adjs = (
            s.query(InventoryMovement).filter(InventoryMovement.movement_type == "adjustment_out").all()
        )
        assert len(adjs) == 0


def test_unified_import_selective_hidden_sheets_and_no_sku_collision(client):
    reg = client.post(
        "/api/auth/register",
        json={
            "legal_name": "Comercio Hojas Ocultas QA",
            "subsector": "minimercado",
            "email": "hidden.sku.qa@example.test",
            "tax_status": "not_responsible",
            "full_name": "Usuario QA",
            "password": "ClaveOculta2026!",
            "accept_data_policy": True,
            "accept_terms_mvp": True,
            "diagnosis": {"M10": [], "M12": [], "M17": "Inventario"},
        },
    )
    assert reg.status_code == 201
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    # Crear previamente TEC-001 para confirmar que el importador evita colisiones y continua en TEC-002
    p_prev = client.post(
        "/api/products",
        headers=headers,
        json={
            "sku": "TEC-001",
            "name": "Cable Existente",
            "category": "Tecnología",
            "unit": "und",
            "cost_price": "5000",
            "sale_price": "10000",
            "vat_rate": "0",
            "initial_stock": "4",
            "min_stock": "1",
        },
    )
    assert p_prev.status_code == 201

    wb = openpyxl.Workbook()
    ws_vis = wb.active
    ws_vis.title = "Septiembre"
    ws_vis.append(["Cantidad", "Articulo", "Valor compra", "Venta", "stock"])
    ws_vis.append([1, "Cargador Pared USB", 12000, 22000, 1])

    ws_hid1 = wb.create_sheet("Maquillaje Extra")
    ws_hid1.sheet_state = "hidden"
    ws_hid1.append(["Cantidad", "Articulo", "Valor compra", "Venta", "stock"])
    ws_hid1.append([1, "Labial Mate Nuevo", 7500, 14000, 2])

    ws_hid2 = wb.create_sheet("Archivo Borrador")
    ws_hid2.sheet_state = "hidden"
    ws_hid2.append(["Cantidad", "Articulo", "Valor compra", "Venta", "stock"])
    ws_hid2.append([1, "Borrador Escolar", 800, 2000, 5])

    buf = io.BytesIO()
    wb.save(buf)
    raw = buf.getvalue()

    prev = client.post(
        "/api/imports/unified?mode=preview",
        headers=headers,
        files={
            "file": (
                "mixto.xlsx",
                raw,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert prev.status_code == 200
    assert prev.json()["hidden_sheets"] == ["Maquillaje Extra", "Archivo Borrador"]
    assert prev.json()["products_count"] == 1
    assert prev.json()["products"][0]["sku"] == "TEC-002"

    commit = client.post(
        "/api/imports/unified?mode=commit",
        headers=headers,
        data={"selected_hidden_sheets": json.dumps(["Maquillaje Extra"])},
        files={
            "file": (
                "mixto.xlsx",
                raw,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert commit.status_code == 201, commit.text
    assert commit.json()["products_created"] == 2
    by_name = {p["name"]: p for p in client.get("/api/products", headers=headers).json()}
    assert by_name["Cargador Pared USB"]["sku"] == "TEC-002"
    assert by_name["Labial Mate Nuevo"]["sku"] == "MAQ-001"
    assert "Borrador Escolar" not in by_name


def test_dashboard_inventory_and_sales_pagination_filtering_and_sorting(client):
    reg = client.post(
        "/api/auth/register",
        json={
            "legal_name": "Comercio Paginacion Filtros QA",
            "subsector": "minimercado",
            "email": "pag.filtros@example.test",
            "full_name": "Admin Filtros",
            "password": "ClavePaginacion2026!",
            "accept_data_policy": True,
            "accept_terms_mvp": True,
            "diagnosis": {"M10": [], "M12": [], "M17": "Inventario"},
        },
    )
    assert reg.status_code == 201
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    # Crear 28 productos sinteticos en 3 categorias y distintos estados de stock/precio
    created_ids = []
    for i in range(1, 29):
        if i <= 10:
            cat, prefix = "Tecnología", "TEC"
        elif i <= 20:
            cat, prefix = "Maquillaje", "MAQ"
        else:
            cat, prefix = "Papelería", "PAP"
        stock = "0" if i == 1 else ("1" if i == 2 else str(i + 2))
        r = client.post(
            "/api/products",
            headers=headers,
            json={
                "sku": f"{prefix}-{i:03d}",
                "name": f"Articulo Sintetico {29 - i:02d}",
                "category": cat,
                "unit": "und",
                "cost_price": str(1000 * i),
                "sale_price": str(2000 * i),
                "vat_rate": "0",
                "initial_stock": stock,
                "min_stock": "2",
            },
        )
        assert r.status_code == 201, r.text
        created_ids.append(r.json()["id"])

    # Crear 26 ventas historicas con metodos de pago y montos variados
    rows_csv = ["sale_number,occurred_at,sku,quantity,unit_price,unit_cost,vat_rate,payment_method"]
    for idx in range(1, 27):
        pay = "transfer" if idx % 2 == 0 else "cash"
        rows_csv.append(
            f"HIST-{idx:03d},2026-08-{(idx % 28) + 1:02d},TEC-005,1,{1000 * idx},5000,0,{pay}"
        )
    imp = client.post(
        "/api/imports/historical-sales?mode=commit",
        headers=headers,
        files={"file": ("ventas_hist.csv", "\n".join(rows_csv).encode(), "text/csv")},
    )
    assert imp.status_code == 201, imp.text

    # Paginacion de Inventarios (25 por pagina) y botones numericos
    p1 = client.get("/dashboard?inv_page=1&inv_sort=sku_asc", headers=headers)
    p2 = client.get("/dashboard?inv_page=2&inv_sort=sku_asc", headers=headers)
    assert p1.status_code == p2.status_code == 200
    inv1 = p1.text.split('id="section-inventory"', 1)[1].split('id="section-sales"', 1)[0]
    inv2 = p2.text.split('id="section-inventory"', 1)[1].split('id="section-sales"', 1)[0]
    assert "25 de 28 productos" in inv1
    assert "26–28 de 28 productos" in inv2
    assert 'aria-current="page">1<' in inv1
    assert 'aria-current="page">2<' in inv2
    # Orden por SKU asc: MAQ-011..MAQ-020, PAP-021..PAP-028 van primero que TEC-*
    assert inv1.index("MAQ-011") < inv1.index("PAP-021") < inv1.index("TEC-001")

    # Filtro por categoria, estado agotado y orden alfabetico/precio
    f_cat = client.get("/dashboard?inv_cat=Maquillaje&inv_sort=price_desc", headers=headers)
    sec_cat = f_cat.text.split('id="section-inventory"', 1)[1].split('id="section-sales"', 1)[0]
    assert "10 de 10 productos" in sec_cat
    assert sec_cat.index("MAQ-020") < sec_cat.index("MAQ-011")

    f_out = client.get("/dashboard?inv_status=out", headers=headers)
    sec_out = f_out.text.split('id="section-inventory"', 1)[1].split('id="section-sales"', 1)[0]
    assert "1 de 1 productos" in sec_out
    assert "TEC-001" in sec_out

    f_alpha = client.get("/dashboard?inv_sort=name_asc", headers=headers)
    sec_alpha = f_alpha.text.split('id="section-inventory"', 1)[1].split('id="section-sales"', 1)[0]
    assert sec_alpha.index("Articulo Sintetico 01") < sec_alpha.index("Articulo Sintetico 25")

    # Filtros, ordenamiento y salto numerico en Ventas
    s_pag = client.get("/dashboard?sales_page=2&sales_sort=total_desc", headers=headers)
    sec_sales = s_pag.text.split('id="section-sales"', 1)[1].split('id="section-forecast"', 1)[0]
    assert "26–26 de 26 ventas" in sec_sales
    assert 'aria-current="page">2<' in sec_sales

    s_cash = client.get("/dashboard?sales_payment=cash&sales_sort=total_desc", headers=headers)
    sec_cash = s_cash.text.split('id="section-sales"', 1)[1].split('id="section-forecast"', 1)[0]
    assert "13 de 13 ventas" in sec_cash

    # Venta a credito + datalist de clientes frecuentes aislado al tenant y filtro sales_payment=credit
    tax_cfg = client.put(
        "/api/company/tax",
        headers=headers,
        json={"status": "not_responsible", "expected_revision": 0, "reason": "Prueba credito QA"},
    )
    assert tax_cfg.status_code == 200
    credit_sale = client.post(
        "/api/sales",
        headers=headers,
        json={
            "customer_label": "Cliente Frecuente QA",
            "payment_method": "credit",
            "tax_revision": tax_cfg.json()["revision"],
            "items": [{"product_id": created_ids[4], "quantity": "1"}],
        },
    )
    assert credit_sale.status_code == 201, credit_sale.text
    s_credit = client.get("/dashboard?sales_payment=credit", headers=headers)
    assert s_credit.status_code == 200
    assert '<option value="Cliente Frecuente QA">' in s_credit.text
    sec_credit = s_credit.text.split('id="section-sales"', 1)[1].split('id="section-forecast"', 1)[0]
    assert "1 de 1 ventas" in sec_credit
