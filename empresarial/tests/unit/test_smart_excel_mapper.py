"""
Pruebas Unitarias para el Mapeador Inteligente de Excel Multi-Hoja (F-DC-124).
"""

import io
from decimal import Decimal

import openpyxl

from app.imports.smart_excel_mapper import (
    analyze_unified_workbook,
    clean_currency_or_number_string,
    inspect_workbook,
    parse_mapped_workbook_products,
)


def create_messy_multi_sheet_excel() -> bytes:
    """Crea un Excel con 3 hojas, títulos en fila 4, formatos COP y columnas sinónimas."""
    wb = openpyxl.Workbook()
    # Hoja 1: Resumen no operativo
    ws1 = wb.active
    ws1.title = "Portada y Notas"
    ws1.append(["EMPRESA COMERCIAL DE SANTANDER S.A.S."])
    ws1.append(["Informe de Inventario 2026"])
    ws1.append([])

    # Hoja 2: Inventario real con encabezados en fila 4
    ws2 = wb.create_sheet(title="Catálogo General")
    ws2.append(["FERRETERÍA CABECERA - BUCARAMANGA"])  # Fila 1
    ws2.append(["Generado el 12 de Noviembre de 2026"])  # Fila 2
    ws2.append([])  # Fila 3 vacía
    # Fila 4: Encabezados con sinónimos colombianos
    ws2.append(["Ref", "Artículo", "Línea", "Costo Unitario", "PVP", "Existencias", "Presentación"])
    # Filas 5+: Datos con moneda colombiana
    ws2.append(
        ["TAL-01", "Taladro Percutor 650W", "Herramientas", "$ 165.000,00", "$ 230.000,00", "15", "und"]
    )
    ws2.append(["CEM-02", "Cemento Gris 50kg", "Obra Gris", "$ 24.500", "$ 32.000", "150", "bulto"])
    ws2.append(
        ["", "Martillo Carpintero 16oz", "Manual", "$ 18.000", "$ 28.000", "24", "und"]
    )  # Sin SKU

    # Hoja 3: Proveedores
    ws3 = wb.create_sheet(title="Proveedores")
    ws3.append(["NIT", "Razón Social"])
    ws3.append(["900123456-1", "Cementos Argos S.A."])

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_clean_currency_or_number_string():
    assert clean_currency_or_number_string("$ 1.250.000,50") == "1250000.50"
    assert clean_currency_or_number_string("$ 25.000") == "25000"
    assert clean_currency_or_number_string("$ 165.000,00") == "165000.00"
    assert clean_currency_or_number_string("12000.50") == "12000.50"
    assert clean_currency_or_number_string("-") == "0"
    assert clean_currency_or_number_string(None) == "0"


def test_inspect_workbook_multi_sheet_and_header_detection():
    excel_bytes = create_messy_multi_sheet_excel()
    # Inspeccionar hoja 2 específicamente
    res = inspect_workbook("inventario.xlsx", excel_bytes, target_sheet="Catálogo General")

    assert "Catálogo General" in res["sheets"]
    assert len(res["sheets"]) == 3
    assert res["selected_sheet"] == "Catálogo General"
    assert res["header_row_index"] == 4  # Detectó automáticamente fila 4
    assert "Artículo" in res["columns"]
    assert "PVP" in res["columns"]

    # Verificar auto-mapeo con sinónimos
    mapping = res["suggested_mapping"]
    assert mapping["sku"] == "Ref"
    assert mapping["name"] == "Artículo"
    assert mapping["category"] == "Línea"
    assert mapping["cost_price"] == "Costo Unitario"
    assert mapping["sale_price"] == "PVP"
    assert mapping["initial_stock"] == "Existencias"
    assert mapping["unit"] == "Presentación"

    # Verificar previsualización de 3 filas
    assert len(res["sample_rows"]) == 3
    assert res["sample_rows"][0]["Artículo"] == "Taladro Percutor 650W"


def test_parse_mapped_workbook_products_and_auto_sku():
    excel_bytes = create_messy_multi_sheet_excel()
    inspect_res = inspect_workbook("inventario.xlsx", excel_bytes, target_sheet="Catálogo General")

    products = parse_mapped_workbook_products(
        filename="inventario.xlsx",
        content=excel_bytes,
        mapping=inspect_res["suggested_mapping"],
        sheet_name="Catálogo General",
        header_row_index=inspect_res["header_row_index"],
    )

    assert len(products) == 3
    # Producto 1
    assert products[0]["sku"] == "TAL-01"
    assert products[0]["name"] == "Taladro Percutor 650W"
    assert products[0]["cost_price"] == Decimal("165000.00")
    assert products[0]["sale_price"] == Decimal("230000.00")
    assert products[0]["initial_stock"] == Decimal("15.000")

    # Producto 3: No tenía SKU en el Excel -> Auto-generó SKU consecutivo
    assert products[2]["name"] == "Martillo Carpintero 16oz"
    assert products[2]["sku"].startswith("AUTO-")
    assert products[2]["cost_price"] == Decimal("18000.00")
    assert products[2]["sale_price"] == Decimal("28000.00")


def test_disambiguated_seven_col_nbsp_headers_and_remaining_stock():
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
            "25 - Socio A",
        ]
    )
    ws.append([1, "Cargador Tipo C", 18000, 35000, 17000, 0, 1, 4250])
    ws.append([6, "Mascarilla Facial", 4000, 9000, 25000, 5, 1, 6250])

    buf = io.BytesIO()
    wb.save(buf)
    raw = buf.getvalue()

    inspected = inspect_workbook("tienda_nbsp.xlsx", raw, target_sheet="Inventario")
    mapping = inspected["suggested_mapping"]
    assert mapping["name"] == "Articulo"
    assert mapping["cost_price"] == "Valor compra"
    assert mapping["sale_price"] == "Venta"
    assert mapping["initial_stock"] == "stock"

    analysis = analyze_unified_workbook("tienda_nbsp.xlsx", raw)
    assert analysis["products_count"] == 2
    assert analysis["sales_count"] == 1
    assert analysis["total_sales_cop"] == "45000.00"

    by_name = {p["name"]: p for p in analysis["products"]}
    assert by_name["Cargador Tipo C"]["cost_price"] == "18000.00"
    assert by_name["Cargador Tipo C"]["sale_price"] == "35000.00"
    assert by_name["Cargador Tipo C"]["initial_stock"] == "1.000"
    assert by_name["Cargador Tipo C"]["units_sold"] == "0.000"

    assert by_name["Mascarilla Facial"]["cost_price"] == "4000.00"
    assert by_name["Mascarilla Facial"]["sale_price"] == "9000.00"
    assert by_name["Mascarilla Facial"]["initial_stock"] == "1.000"
    assert by_name["Mascarilla Facial"]["units_sold"] == "5.000"
    assert by_name["Mascarilla Facial"]["stock_is_remaining"] is True


def test_repeated_rows_unsplit_structured_names_stacked_headers_variants_and_skip_sheet():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Resumen Comercial"
    ws.append(["Cantidad", "Articulo", "Valor compra", "Venta", "Ganancia", "Ventas", "stock"])
    # Filas repetidas por unidad (2 vendidas, 1 en stock)
    ws.append([1, "Cable USB Ref 2", 8000, 15000, 7000, 1, 0])
    ws.append([1, "Cable USB Ref 2", 8000, 15000, 0, 0, 1])
    ws.append([1, "Cable USB Ref 2", 8000, 15000, 7000, 1, 0])
    # Nombres con '/' y 'x 10' que NO deben partirse en combos
    ws.append([1, "Base Tono/5", 12000, 22000, 0, 0, 1])
    ws.append([1, "Panitos Empaque x 10", 5000, 9500, 4500, 1, 0])
    # Filas de corte de mes, totales y segundo bloque de encabezados apilado
    ws.append(["", "MARZO", "", "", "", "", ""])
    ws.append(["", "", "", "", 100000, "", ""])
    ws.append(["Cantidad", "Articulo", "Valor compra", "Venta", "Ganancia", "Ventas", "stock"])
    ws.append([1, "Base Tono/5", 12000, 22000, 10000, 1, 0])

    # Hoja 2: Catalogo sin columna 'stock' ni 'Ventas' (continuaciones vacías, variantes y precios de lote)
    ws_cat = wb.create_sheet("Catalogo General")
    ws_cat.append(["Cantidad", "Articulo", "Valor compra", "Venta", "25 - Socio A"])
    # Continuacion vacia (celdas combinadas visualmente) -> mantiene precio unitario y stock=3
    ws_cat.append([3, "Organizador Modular", 10000, 20000, 2500])
    ws_cat.append(["", "", 10000, 20000, 2500])
    ws_cat.append(["", "", 10000, 20000, 2500])
    # Grupo de variantes nombradas (Cantidad=3 seguido de 2 filas con Cantidad vacia)
    ws_cat.append([3, "Tinta Gel Azul", 2500, 5000, 625])
    ws_cat.append(["", "Tinta Gel Roja", 2500, 5000, 625])
    ws_cat.append(["", "Tinta Gel Negra", 2500, 5000, 625])
    # Fila unitaria + fila por lote (5 * unitario)
    ws_cat.append([1, "Bolsita Sorpresa", 4000, 7000, 750])
    ws_cat.append([5, "Bolsita Sorpresa", 20000, 35000, 3750])

    # Hoja 3: Hoja auxiliar no comercial (debe ignorarse por completo)
    ws_aux = wb.create_sheet("Hoja Extra")
    ws_aux.append(["Concepto", "Observacion", "Nota"])
    ws_aux.append(["Caja menor", "Revisar viernes", "OK"])

    buf = io.BytesIO()
    wb.save(buf)
    analysis = analyze_unified_workbook("multi_patron.xlsx", buf.getvalue())

    names = {p["name"] for p in analysis["products"]}
    assert "Articulo" not in names
    assert "MARZO" not in names
    assert "Caja menor" not in names
    assert names == {
        "Cable USB Ref 2",
        "Base Tono/5",
        "Panitos Empaque x 10",
        "Organizador Modular",
        "Tinta Gel Azul",
        "Tinta Gel Roja",
        "Tinta Gel Negra",
        "Bolsita Sorpresa",
    }

    by_name = {p["name"]: p for p in analysis["products"]}
    assert by_name["Cable USB Ref 2"]["initial_stock"] == "1.000"
    assert by_name["Cable USB Ref 2"]["units_sold"] == "2.000"
    assert by_name["Base Tono/5"]["initial_stock"] == "1.000"
    assert by_name["Base Tono/5"]["units_sold"] == "1.000"
    assert by_name["Panitos Empaque x 10"]["units_sold"] == "1.000"
    assert by_name["Organizador Modular"]["initial_stock"] == "3.000"
    assert by_name["Organizador Modular"]["cost_price"] == "10000.00"
    assert by_name["Organizador Modular"]["sale_price"] == "20000.00"
    assert by_name["Tinta Gel Azul"]["initial_stock"] == "1.000"
    assert by_name["Tinta Gel Roja"]["initial_stock"] == "1.000"
    assert by_name["Tinta Gel Negra"]["initial_stock"] == "1.000"
    assert by_name["Bolsita Sorpresa"]["initial_stock"] == "6.000"
    assert by_name["Bolsita Sorpresa"]["cost_price"] == "4000.00"
    assert by_name["Bolsita Sorpresa"]["sale_price"] == "7000.00"
    # Solo se registraron las ventas reales de Resumen Comercial (no se fabricaron ventas de Catalogo General)
    assert analysis["sales_count"] == 4


def test_thematic_sku_category_inference_and_existing_sku_collision_avoidance():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Catalogo Mixto"
    ws.append(["Cantidad", "Articulo", "Valor compra", "Venta", "stock"])
    ws.append([1, "Cargador Rapido USB", 12000, 22000, 1])
    ws.append([1, "Labial Mate Rojo", 8000, 15000, 1])
    ws.append([1, "Cuaderno Argollado 100h", 5000, 9500, 1])

    buf = io.BytesIO()
    wb.save(buf)
    raw = buf.getvalue()

    res = analyze_unified_workbook("inventario_mixto.xlsx", raw)
    by_name = {p["name"]: p for p in res["products"]}
    assert by_name["Cargador Rapido USB"]["sku"] == "TEC-001"
    assert by_name["Cargador Rapido USB"]["category"] == "Tecnología"
    assert by_name["Labial Mate Rojo"]["sku"] == "MAQ-001"
    assert by_name["Labial Mate Rojo"]["category"] == "Maquillaje"
    assert by_name["Cuaderno Argollado 100h"]["sku"] == "PAP-001"
    assert by_name["Cuaderno Argollado 100h"]["category"] == "Papelería"

    res_next = analyze_unified_workbook(
        "inventario_mixto.xlsx",
        raw,
        existing_skus={"TEC-001", "MAQ-001"},
    )
    next_by_name = {p["name"]: p for p in res_next["products"]}
    assert next_by_name["Cargador Rapido USB"]["sku"] == "TEC-002"
    assert next_by_name["Labial Mate Rojo"]["sku"] == "MAQ-002"
    assert next_by_name["Cuaderno Argollado 100h"]["sku"] == "PAP-001"


def test_hidden_sheets_excluded_by_default_and_selectively_included():
    wb = openpyxl.Workbook()
    ws_vis = wb.active
    ws_vis.title = "Septiembre"
    ws_vis.append(["Cantidad", "Articulo", "Valor compra", "Venta", "stock"])
    ws_vis.append([1, "Cargador Portatil", 15000, 28000, 1])

    ws_hid1 = wb.create_sheet("Maquillaje Oculto")
    ws_hid1.sheet_state = "hidden"
    ws_hid1.append(["Cantidad", "Articulo", "Valor compra", "Venta", "stock"])
    ws_hid1.append([1, "Rubor Polvo", 7000, 14000, 1])

    ws_hid2 = wb.create_sheet("Papeleria Archivo")
    ws_hid2.sheet_state = "hidden"
    ws_hid2.append(["Cantidad", "Articulo", "Valor compra", "Venta", "stock"])
    ws_hid2.append([1, "Lapicero Azul", 1000, 2500, 1])

    buf = io.BytesIO()
    wb.save(buf)
    raw = buf.getvalue()

    default_res = analyze_unified_workbook("archivo_oculto.xlsx", raw)
    assert default_res["hidden_sheets"] == ["Maquillaje Oculto", "Papeleria Archivo"]
    assert default_res["visible_sheets"] == ["Septiembre"]
    assert default_res["products_count"] == 1
    assert default_res["products"][0]["name"] == "Cargador Portatil"

    sel_res = analyze_unified_workbook(
        "archivo_oculto.xlsx",
        raw,
        selected_hidden_sheets=["Maquillaje Oculto"],
    )
    assert sel_res["selected_hidden_sheets"] == ["Maquillaje Oculto"]
    assert sel_res["products_count"] == 2
    assert {p["name"] for p in sel_res["products"]} == {"Cargador Portatil", "Rubor Polvo"}
