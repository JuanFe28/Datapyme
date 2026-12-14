"""Conciliación independiente de cobro, inventario e indicadores del piloto."""

import io
from decimal import Decimal

import openpyxl
import pytest
from fastapi import HTTPException
from test_company_tax import account
from test_unified_excel_and_activation_ux import _build_multi_sheet_excel

from app.core.commercial_service import parse_colombian_decimal
from app.core.models import Product, Sale
from app.imports.smart_excel_mapper import analyze_unified_workbook, parse_mapped_workbook_products
from app.telemetry.impact_service import compute_platform_impact_telemetry


def test_preserve_colombian_monetary_grouping_and_quantity_precision():
    assert parse_colombian_decimal("1.250.000") == 1250000
    assert parse_colombian_decimal("$ 1.250") == 1250
    assert parse_colombian_decimal("1.250", Decimal("0.001")) == Decimal("1.25")


def test_import_percentage_formats_and_reject_invalid_vat():
    wb = openpyxl.Workbook()
    sheet = wb.active
    sheet.title = "Inventario"
    mapping = dict(
        zip(
            ("sku", "name", "cost_price", "sale_price", "initial_stock", "vat_rate"),
            ("Código", "Producto", "Costo", "Precio", "Stock", "IVA"),
            strict=True,
        )
    )
    sheet.append(list(mapping.values()))
    for code, rate in [("A", 0), ("B", "5 %"), ("C", 0.19)]:
        sheet.append([code + "01", "Producto " + code, 1000, 2000, 3, rate])
    sheet["F4"].number_format = "0%"

    def readers():
        buf = io.BytesIO()
        wb.save(buf)
        return (
            lambda: analyze_unified_workbook("datos.xlsx", buf.getvalue())["products"],
            lambda: parse_mapped_workbook_products("datos.xlsx", buf.getvalue(), mapping),
        )

    for reader in readers():
        assert {p["sku"]: Decimal(p["vat_rate"]) for p in reader()} == {"A01": 0, "B01": 5, "C01": 19}
    for invalid in ("-1%", "101", "duda"):
        sheet["F3"] = invalid
        for reader in readers():
            with pytest.raises(HTTPException) as error:
                reader()
            assert error.value.status_code == 422 and "Fila 3" in error.value.detail


def test_mixed_company_requires_explicit_product_vat_when_importing_sales(client):
    h = account(client)
    profile = client.put(
        "/api/company/tax",
        headers=h,
        json={
            "status": "responsible",
            "vat_scope": "per_product",
            "default_vat_rate": "19",
            "reason": "Prueba de IVA por producto",
            "expected_revision": 0,
        },
    )
    assert profile.status_code == 200

    def send(content):
        return client.post(
            "/api/imports/unified?mode=commit",
            headers=h,
            files={
                "file": (
                    "datos.xlsx",
                    content,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )

    raw = _build_multi_sheet_excel()
    blocked = send(raw)
    assert blocked.status_code == 422 and "Falta el IVA" in blocked.text
    assert not client.get("/api/products", headers=h).json()
    wb = openpyxl.load_workbook(io.BytesIO(raw))
    wb.active["G1"] = "IVA"
    wb.active["G2"] = "19 %"
    wb.active["G3"] = 0
    wb["Ventas"]["E2"] = 11900
    buf = io.BytesIO()
    wb.save(buf)
    committed = send(buf.getvalue())
    assert committed.status_code == 201, committed.text
    with client.app.state.Session() as db:
        sales = db.query(Sale).all()
        assert sum(row.total for row in sales) == 23800 + 22500
        assert sum(row.vat_total for row in sales) == 3800


def test_excel_cannot_select_non_responsibility_for_the_company(client):
    h = account(client)
    files = {
        "file": (
            "datos.xlsx",
            _build_multi_sheet_excel(),
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
    }
    for mode, status in [("preview", 200), ("commit", 409)]:
        r = client.post(f"/api/imports/unified?mode={mode}", headers=h, files=files)
        assert r.status_code == status, r.text
        state = client.get("/api/company/tax", headers=h).json()
        assert (state["status"], state["revision"]) == ("pending", 0)
        with client.app.state.Session() as db:
            assert db.query(Product).count() == db.query(Sale).count() == 0


@pytest.mark.parametrize(
    ("scope", "rate", "tax", "prices"),
    [
        ("none", 0, 0, [10000, 4000, 1000]),
        ("all_products", 19, 3800, [11900, 4760, 1190]),
        ("all_products", 5, 1000, [10500, 4200, 1050]),
        ("per_product", 19, 2630, [11900, 4200, 1000]),
    ],
)
def test_sale_prices_charts_stock_and_void(client, scope, rate, tax, prices):
    h = account(client)
    items = []
    for sku, price, cost, vat, qty, discount in [
        ("AAA", 10000, 6000, 19, "1.250", 500),
        ("BBB", 4000, 2500, 5, "2", 1000),
        ("CCC", 1000, 600, 0, "1", 0),
    ]:
        product = client.post(
            "/api/products",
            headers=h,
            json={
                "sku": sku,
                "name": "Producto " + sku,
                "unit": "kg",
                "sale_price": str(price),
                "cost_price": str(cost),
                "initial_stock": "10",
                "vat_rate": str(vat),
                "category": sku,
            },
        )
        assert product.status_code == 201, product.text
        items.append({"product_id": product.json()["id"], "quantity": qty, "discount": str(discount)})
    result = client.put(
        "/api/company/tax",
        headers=h,
        json={
            "status": "responsible" if rate else "not_responsible",
            "vat_scope": scope,
            "default_vat_rate": str(rate),
            "reason": "Validación sintética",
            "expected_revision": 0,
            "apply_to_products": False,
        },
    )
    assert result.status_code == 200, result.text
    sale = client.post(
        "/api/sales", headers=h, json={"tax_revision": 1, "payment_method": "cash", "items": items}
    )
    assert sale.status_code == 201, sale.text
    record = sale.json()
    for key, value in {
        "subtotal": 21500,
        "discount_total": 1500,
        "vat_total": tax,
        "total": 20000 + tax,
        "cogs_total": 13100,
    }.items():
        assert Decimal(record[key]) == value, key
    page = client.get("/dashboard", headers=h).context
    assert sorted(Decimal(p["final_price"]) for p in page["products"]) == sorted(prices)
    kpi = page["kpi_payload"]["kpis"]
    for key, value in {
        "net_revenue": 20000,
        "gross_profit": 6900,
        "gross_margin_pct": 34.5,
        "gross_total_with_vat": 20000 + tax,
        "inventory_value_at_cost": 77900,
    }.items():
        assert Decimal(kpi[key]) == value, key

    def check_charts(report):
        for key in ("category_distribution", "payment_method_distribution"):
            assert sum(Decimal(row["net_revenue"]) for row in report[key]) == 20000
        assert sum(report["series"]["revenue"]) == 20000
        assert sum(report["series"]["net_profit"]) == 6900

    check_charts(page["profitability"])
    with client.app.state.Session() as db:
        dist = compute_platform_impact_telemetry(db)["tax_distribution"]
        taxed = {"none": 0, "all_products": 3, "per_product": 2}[scope]
        assert dist["products_taxed_count"] == taxed
        assert dist["products_without_vat_count"] == 3 - taxed
        assert dist["products_pending_count"] == 0
        db.get(Product, items[0]["product_id"]).is_active = False
        db.commit()
    check_charts(client.get("/dashboard", headers=h).context["profitability"])
    with client.app.state.Session() as db:
        db.get(Product, items[0]["product_id"]).is_active = True
        db.commit()
    assert client.post(f"/api/sales/{record['id']}/void", headers=h).status_code == 200
    after = client.get("/dashboard", headers=h).context
    assert Decimal(after["kpi_payload"]["kpis"]["inventory_value_at_cost"]) == 91000
    assert Decimal(after["kpi_payload"]["kpis"]["gross_total_with_vat"]) == 0
    assert sum(after["profitability"]["series"]["revenue"]) == 0
