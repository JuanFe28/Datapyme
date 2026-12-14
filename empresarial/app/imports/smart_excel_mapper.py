"""
Servicio de Mapeo Inteligente de Excel Multi-Hoja y Diccionario de Sinónimos Comerciales (F-DC-124).
100% Python puro con openpyxl y csv, cero APIs externas.
"""

import io
import re
import statistics
import unicodedata
import zipfile
from collections import Counter, defaultdict
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import openpyxl
from fastapi import HTTPException

from app.core.commercial_service import normalize_unit_of_measure

ALLOWED_EXTENSIONS = {".xlsx", ".csv"}
MAX_SCAN_ROWS = 15
MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MiB
MAX_ROWS_LIMIT = 20000

# Diccionario de sinónimos comerciales colombianos normalizados (sin acentos, minúsculas)
SYNONYMS_MAP: dict[str, list[str]] = {
    "vat_rate": ["vat_rate", "iva", "tarifa_iva", "porcentaje_iva"],
    "sku": [
        "sku",
        "codigo",
        "ref",
        "referencia",
        "cod",
        "articulo_id",
        "cod_articulo",
        "referencia_producto",
        "codigo_barra",
        "codigo_barras",
        "id",
    ],
    "name": [
        "nombre",
        "producto",
        "descripcion",
        "articulo",
        "detalle",
        "mercancia",
        "item",
        "nombre_producto",
        "descripcion_producto",
    ],
    "category": [
        "categoria",
        "linea",
        "grupo",
        "familia",
        "tipo",
        "clase",
        "departamento",
        "seccion",
        "rubro",
        "categoria_producto",
    ],
    "cost_price": [
        "cost_price",
        "costo",
        "precio_costo",
        "costo_unitario",
        "valor_compra",
        "valor_de_compra",
        "precio_compra",
        "precio_de_compra",
        "compra",
        "costo_promedio",
        "val_costo",
        "vlr_costo",
    ],
    "sale_price": [
        "sale_price",
        "precio_venta",
        "precio_de_venta",
        "valor_venta",
        "valor_de_venta",
        "venta",
        "pvp",
        "precio",
        "precio_publico",
        "precio_final",
        "val_venta",
        "vlr_venta",
        "precio_unitario",
        "valor_unitario",
        "tarifa",
    ],
    "initial_stock": [
        "initial_stock",
        "stock",
        "stock_actual",
        "existencias",
        "existencia",
        "saldo",
        "bodega",
        "inventario",
        "cant_disponible",
        "disponible",
        "cantidad",
        "cant",
        "unidades",
        "cant_actual",
    ],
    "min_stock": [
        "stock_minimo",
        "min_stock",
        "minimo",
        "alerta_stock",
        "punto_reorden",
        "seguridad",
    ],
    "unit": [
        "unidad",
        "medida",
        "presentacion",
        "unit",
        "und",
        "uom",
    ],
}

_EXPLICIT_STOCK_SYNONYMS: tuple[str, ...] = (
    "initial_stock",
    "stock",
    "stock_actual",
    "existencias",
    "existencia",
    "saldo",
    "bodega",
    "inventario",
    "cant_disponible",
    "disponible",
)

_FALLBACK_QTY_SYNONYMS: tuple[str, ...] = (
    "cantidad",
    "cant",
    "unidades",
    "cant_actual",
)

_PROFIT_AND_DERIVED_HEADERS: set[str] = {
    "ganancia",
    "ganancias",
    "utilidad",
    "utilidades",
    "utilidad_bruta",
    "utilidad_neta",
    "margen",
    "margen_bruto",
    "profit",
    "rentabilidad",
}

_COST_HEADER_TOKENS: tuple[str, ...] = (
    "compra",
    "costo",
    "cost",
    "adquisicion",
    "proveedor",
)

_PRIMARY_SALE_PRICE_SYNONYMS: list[str] = [
    "sale_price",
    "precio_venta",
    "precio_de_venta",
    "valor_venta",
    "valor_de_venta",
    "venta",
    "pvp",
    "precio",
    "precio_publico",
    "precio_final",
    "val_venta",
    "vlr_venta",
    "precio_unitario",
    "valor_unitario",
    "tarifa",
]


def _excel_value(cell: Any) -> Any:
    """Conservar el porcentaje mostrado en Excel, que almacena 19 % como 0.19."""
    value = cell.value
    if isinstance(value, (float, int)) and "%" in (cell.number_format or ""):
        return f"{Decimal(str(value)) * 100:f}%"
    return value


def _vat_percentage(value: Any, row: int, *, default: str | None = None) -> Decimal:
    text = "" if value is None else str(value).strip()
    if not text:
        if default is None:
            raise HTTPException(422, f"Fila {row}: indica el IVA del producto, incluso si es 0.")
        return Decimal(default)
    if re.fullmatch(r"\d{1,3}(?:[.,]\d+)?\s*%?", text):
        rate = Decimal(text.rstrip("%").strip().replace(",", "."))
        if rate <= 100 and rate == rate.quantize(Decimal("0.01")):
            return rate.quantize(Decimal("0.01"))
    raise HTTPException(
        422, f"Fila {row}: revisa la tarifa de IVA. Usa un porcentaje entre 0 y 100 con hasta dos decimales."
    )


def _clean_header_label(val: Any) -> str:
    """Normaliza espacios duros (NBSP) y saltos de línea en nombres de columna."""
    return re.sub(r"\s+", " ", str(val or "").replace("\xa0", " ")).strip()


def normalize_text(text: str) -> str:
    """Elimina acentos, caracteres especiales y convierte a minúsculas con guiones bajos."""
    if not text:
        return ""
    raw = str(text).replace("\xa0", " ")
    nfkd = unicodedata.normalize("NFKD", raw)
    without_accents = "".join(c for c in nfkd if not unicodedata.combining(c))
    cleaned = re.sub(r"[^\w\s]", "", without_accents).strip().lower()
    return re.sub(r"[\s\-]+", "_", cleaned)


def clean_currency_or_number_string(val: Any) -> str:
    """
    Limpia cadenas numéricas y monetarias colombianas ($ 125.000,00 -> 125000.00).
    Maneja comas y puntos según el estándar contable.
    """
    if val is None:
        return "0"
    s = str(val).strip()
    if not s or s.lower() in ("none", "null", "nan", "-"):
        return "0"
    # Eliminar signo peso, espacios y letras
    cleaned = re.sub(r"[^\d.,\-]", "", s)
    if not cleaned:
        return "0"

    # Si contiene punto y coma: detectar si punto es miles y coma es decimal
    if "." in cleaned and "," in cleaned:
        # En Colombia $ 1.250.000,50 -> punto miles, coma decimal
        if cleaned.rfind(",") > cleaned.rfind("."):
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            # 1,250,000.50 -> coma miles, punto decimal
            cleaned = cleaned.replace(",", "")
    elif "," in cleaned:
        # Solo coma: si tiene 2 dígitos al final, es decimal; si tiene 3, podría ser miles
        parts = cleaned.split(",")
        if len(parts) == 2 and len(parts[1]) in (1, 2):
            cleaned = cleaned.replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    elif "." in cleaned:
        # Solo puntos: si tiene más de un punto, son separadores de miles ($ 1.250.000)
        if cleaned.count(".") > 1:
            cleaned = cleaned.replace(".", "")
        else:
            parts = cleaned.split(".")
            # Si tiene 3 dígitos después del único punto ($ 25.000), en Colombia es miles
            if len(parts) == 2 and len(parts[1]) == 3 and int(parts[0]) >= 1:
                cleaned = cleaned.replace(".", "")
    return cleaned or "0"


IGNORED_SHEET_KEYWORDS = (
    "dashboard",
    "resumen_ejecutivo",
    "resumen_financiero",
    "resumen_gastos",
    "estado_financiero",
    "inversion",
    "inversiones",
    "gasto",
    "gastos",
    "egreso",
    "egresos",
    "nomina",
    "balance",
)

IGNORED_TITLE_KEYWORDS = (
    "estado_financiero",
    "inversion_inicial",
    "gastos_sacados",
    "resumen_gastos",
    "gastos_del_flujo",
)

IGNORED_ROW_TERMS = {
    "total",
    "subtotal",
    "resumen",
    "resumen_flujo",
    "utilidad",
    "utilidad_neta",
    "inversion",
    "total_inversion",
    "total_ingresos",
    "total_gastos",
    "pago_vale",
    "pago_juan",
    "pasaje",
    "aporte",
    "efectivo",
    "transferencia",
}

CANONICAL_PRODUCT_ALIASES: dict[str, str] = {
    "clasico": "Clásico",
    "supreme": "Supreme",
    "supremo": "Supreme",
    "bite": "Bite",
    "bites": "Bite",
    "mini": "Mini",
    "minis": "Mini",
    "adicional": "Adicional",
    "adicionales": "Adicional",
}

_CATEGORY_SKU_CATALOG: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "Tecnología",
        "TEC",
        (
            "tecnolog",
            "cargador",
            "cable",
            "usb",
            "tipo c",
            "lightning",
            "audifono",
            "auricular",
            "manos libres",
            "mouse",
            "teclado",
            "parlante",
            "adaptador",
            "funda",
            "protector pantalla",
            "vidrio templado",
            "hidrogel",
            "memoria",
            "pendrive",
            "micro sd",
            "smartwatch",
            "reloj inteligente",
            "powerbank",
            "power bank",
            "bateria",
            "microfono",
            "camara",
            "hdmi",
            "bluetooth",
            "celular",
            "telefono",
            "computador",
            "portatil",
            "tablet",
            "tripode",
            "aro de luz",
            "router",
            "hub",
            "soporte celular",
            "control remoto",
            "diadema gamer",
        ),
    ),
    (
        "Maquillaje",
        "MAQ",
        (
            "maquillaj",
            "labial",
            "rubor",
            "sombra",
            "sombras",
            "delineador",
            "pestanina",
            "mascara de pestanas",
            "corrector",
            "brocha",
            "polvo compacto",
            "polvo suelto",
            "base mate",
            "base liquida",
            "base de maquillaje",
            "brillo",
            "gloss",
            "iluminador",
            "fijador",
            "contorno",
            "primer",
            "esponja",
            "blender",
            "borla",
            "encrespador",
            "cejas",
            "paleta",
            "tinta de labios",
            "lapiz labial",
            "lapiz de ojos",
            "lapiz de cejas",
            "shimmer",
            "pestana",
            "pestanas",
            "rimel",
            "tintura",
            "betun cejas",
        ),
    ),
    (
        "Cuidado Personal",
        "PER",
        (
            "cuidado personal",
            "perfumeria",
            "perfume",
            "fragancia",
            "splash",
            "locion",
            "crema",
            "micelar",
            "agua micelar",
            "mascarilla",
            "colageno",
            "serum",
            "exfoliante",
            "shampoo",
            "acondicionador",
            "gel",
            "panito",
            "panitos",
            "toallita",
            "desmaquillante",
            "bloqueador",
            "protector solar",
            "jabon",
            "mantequilla corporal",
            "body mist",
            "velo facial",
            "parche",
            "parches",
            "termoprotector",
            "tratamiento capilar",
            "aceite corporal",
        ),
    ),
    (
        "Papelería",
        "PAP",
        (
            "papeler",
            "miscelanea",
            "cuaderno",
            "lapicero",
            "esfero",
            "resaltador",
            "carpeta",
            "cartulina",
            "pegante",
            "colbon",
            "tijera",
            "borrador",
            "regla",
            "marcador",
            "libreta",
            "block",
            "cinta adhesiva",
            "grapadora",
            "tempera",
            "colores",
            "plastilina",
            "agenda",
            "sacapuntas",
            "archivador",
            "folder",
            "sobre",
            "corrector liquido",
            "lapiz escolar",
            "lapiz hb",
        ),
    ),
    (
        "Ropa y Prendas",
        "ROP",
        (
            "ropa",
            "prenda",
            "pijama",
            "camisa",
            "camiseta",
            "pantalon",
            "blusa",
            "short",
            "capri",
            "vestido",
            "chaqueta",
            "media",
            "medias",
            "calcetin",
            "sudadera",
            "billetera",
            "bolso",
            "cartera",
        ),
    ),
    (
        "Ferretería",
        "FER",
        (
            "ferreter",
            "taladro",
            "martillo",
            "tornillo",
            "tuerca",
            "clavo",
            "pintura",
            "llave",
            "destornillador",
            "alicate",
            "pegamento",
            "cemento",
            "tubo",
            "broca",
            "cinta aislante",
            "bombillo",
        ),
    ),
    (
        "Alimentos y Bebidas",
        "ALI",
        (
            "alimento",
            "bebida",
            "cafe",
            "panela",
            "galleta",
            "chocolate",
            "jugo",
            "gaseosa",
            "snack",
            "dulce",
            "postre",
            "harina",
            "arroz",
            "waffle",
            "helado",
        ),
    ),
    (
        "Hogar",
        "HOG",
        (
            "hogar",
            "organizador",
            "vaso",
            "termo",
            "taza",
            "plato",
            "olla",
            "sarten",
            "toalla",
            "sabana",
            "almohada",
            "lampara",
        ),
    ),
    (
        "Accesorios",
        "ACC",
        (
            "accesorio",
            "arete",
            "collar",
            "pulsera",
            "anillo",
            "gafa",
            "lente",
            "diadema",
            "mona",
            "pinza",
            "hebilla",
            "estuche",
        ),
    ),
)

_GENERIC_CONTAINER_NAMES = {
    "general",
    "inventario",
    "catalogo",
    "catalogo_general",
    "productos",
    "producto",
    "ventas",
    "venta",
    "flujo",
    "datos",
    "resumen",
    "resumen_comercial",
    "hoja",
    "hoja1",
    "hoja_1",
    "hoja_principal",
    "sheet1",
    "sheet_1",
    "sin_categoria",
    "varios",
}

_MONTH_ONLY_RE = re.compile(
    r"^(?:mes_de_)?(?:enero|febrero|marzo|abril|mayo|junio|julio|agosto|se[pt]*iembre|octubre|noviembre|diciembre)(?:_\d{4})?$"
)


def _prefix_from_label(label: str) -> str:
    norm = re.sub(r"[^a-z]", "", normalize_text(label))
    if len(norm) >= 3:
        return norm[:3].upper()
    return (norm.upper() + "XXX")[:3] if norm else "GEN"


def _match_category_catalog(text_norm: str) -> tuple[str, str] | None:
    if not text_norm:
        return None
    padded = text_norm.replace("_", " ")
    best_cat: str | None = None
    best_prefix: str | None = None
    best_score = 0
    for cat_name, prefix, keywords in _CATEGORY_SKU_CATALOG:
        score = 0
        for kw in keywords:
            if re.search(rf"(?<![a-z0-9]){re.escape(kw)}(?:e?s)?(?![a-z0-9])", padded):
                score += 2 if " " in kw else 1
        if score > best_score:
            best_score = score
            best_cat = cat_name
            best_prefix = prefix
    if best_cat and best_prefix:
        return best_cat, best_prefix
    return None


def infer_category_and_sku_prefix(
    product_name: str,
    explicit_category: str = "",
    sheet_name: str = "",
    filename: str = "",
) -> tuple[str, str]:
    """
    Deduce categoría comercial y prefijo de SKU de 3 letras (ej. TEC, MAQ, PAP)
    en Python determinista sin IA externa.
    """
    exp_clean = _clean_header_label(explicit_category)
    exp_norm = normalize_text(exp_clean)
    if exp_clean and exp_norm not in _GENERIC_CONTAINER_NAMES:
        matched = _match_category_catalog(exp_norm)
        if matched:
            return matched[0], matched[1]
        return exp_clean[:90], _prefix_from_label(exp_clean)

    name_norm = normalize_text(product_name)
    sheet_norm = normalize_text(sheet_name)
    file_norm = normalize_text(Path(filename).stem if filename else "")

    is_thematic_sheet = (
        bool(sheet_norm)
        and sheet_norm not in _GENERIC_CONTAINER_NAMES
        and not _MONTH_ONLY_RE.fullmatch(sheet_norm)
    )
    sheet_match = _match_category_catalog(sheet_norm) if is_thematic_sheet else None
    file_match = _match_category_catalog(file_norm)
    name_match = _match_category_catalog(name_norm)

    if name_match:
        # Desambiguar términos compartidos (ej. "base" o "tinta") si el nombre solo aporta coincidencia leve y la hoja es temática
        if name_norm in ("base", "tinta", "lapiz", "gel", "pinza", "protector") and sheet_match:
            return sheet_match
        return name_match

    if sheet_match:
        return sheet_match
    if is_thematic_sheet and len(sheet_norm) >= 3:
        clean_sheet_title = _clean_header_label(sheet_name)[:90]
        return clean_sheet_title, _prefix_from_label(clean_sheet_title)
    if file_match:
        return file_match
    return "General", "GEN"


def _is_ignored_sheet(sheet_name: str, matrix: list[list[Any]]) -> bool:
    norm_s = normalize_text(sheet_name)
    if any(kw in norm_s for kw in IGNORED_SHEET_KEYWORDS):
        return True
    top_cells = [
        normalize_text(str(c)) for row in matrix[:4] for c in row if c is not None and str(c).strip()
    ]
    joined = " ".join(top_cells)
    return any(kw in joined for kw in IGNORED_TITLE_KEYWORDS)


def _extract_contiguous_header_block(row: list[Any]) -> tuple[int, list[str]]:
    """Extrae el bloque contiguo principal de encabezados ignorando márgenes y cuadros laterales."""
    start = 0
    while start < len(row) and not _clean_header_label(row[start]):
        start += 1
    if start >= len(row):
        return 0, []
    headers: list[str] = []
    idx = start
    while idx < len(row):
        val = _clean_header_label(row[idx])
        if not val:
            break
        headers.append(val)
        idx += 1
    return start, headers


def canonicalize_product_name(raw_name: str, seen_canonical: dict[str, str] | None = None) -> str:
    """Normaliza variantes ortográficas, tildes y mayúsculas de un producto."""
    cleaned = re.sub(r"\s+", " ", _clean_unified_text(raw_name, 180)).strip()
    if not cleaned:
        return ""
    key = normalize_text(cleaned)
    if key in CANONICAL_PRODUCT_ALIASES:
        return CANONICAL_PRODUCT_ALIASES[key]
    if seen_canonical is not None:
        if key in seen_canonical:
            prev = seen_canonical[key]
            if any(ord(ch) > 127 for ch in cleaned) and not any(ord(ch) > 127 for ch in prev):
                seen_canonical[key] = cleaned
            return seen_canonical[key]
        pretty = cleaned.title() if cleaned.islower() or cleaned.isupper() else cleaned
        seen_canonical[key] = pretty
        return pretty
    return cleaned.title() if cleaned.islower() or cleaned.isupper() else cleaned


def _split_raw_product_combo_items(
    raw_text: str,
    seen_canonical: dict[str, str] | None = None,
) -> list[tuple[str, Decimal]]:
    """Extrae lista de (producto_canonico, cantidad) desde celdas simples o con combos."""
    s = re.sub(r"\s+", " ", _clean_unified_text(raw_text, 180)).strip()
    if not s:
        return []
    s = re.sub(r"\((\d+(?:[.,]\d+)?)\)", r" x\1", s)
    s = re.sub(r"(?i)([a-záéíóúñ]{2,})\s*[x*]\s*(\d+(?:[.,]\d+)?)(?![a-z])", r"\1 x\2", s)
    s = re.sub(r"(?i)(\bx\s*\d+(?:[.,]\d+)?)\s+(?=[a-záéíóúñ])", r"\1 | ", s)
    parts = re.split(r"\s*(?:\||\/|\+|&|\s+y\s+|\s+e\s+)\s*", s, flags=re.IGNORECASE)

    parsed: list[tuple[str, Decimal]] = []
    for part in parts:
        chunk = part.strip()
        if not chunk:
            continue
        m = re.search(
            r"(?i)(?:^|\s)[x*]\s*(\d+(?:[.,]\d+)?)(?!\s*(?:cm|mm|m|ml|g|kg|oz|lb|w)\b)\s*$",
            chunk,
        )
        if not m:
            m = re.search(
                r"(?i)\bx\s*(\d+(?:[.,]\d+)?)(?!\s*(?:cm|mm|m|ml|g|kg|oz|lb|w)\b)\b",
                chunk,
            )
        qty = Decimal("1.000")
        name_part = chunk
        if m:
            try:
                q_val = Decimal(m.group(1).replace(",", ".")).quantize(Decimal("0.001"))
                if q_val > 0:
                    qty = q_val
            except (InvalidOperation, ValueError):
                qty = Decimal("1.000")
            name_part = (chunk[: m.start()] + " " + chunk[m.end() :]).strip()
        cname = canonicalize_product_name(name_part, seen_canonical)
        if cname:
            parsed.append((cname, qty))
    return parsed


def parse_product_cell_and_combos(
    raw_text: str,
    line_value: Decimal,
    known_unit_prices: dict[str, Decimal] | None = None,
    seen_canonical: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """
    Descompone una celda de producto (con multiplicadores xN y/o combos combinados)
    en ítems normalizados repartiendo proporcionalmente `line_value` al peso exacto.
    """
    items = _split_raw_product_combo_items(raw_text, seen_canonical)
    if not items:
        return []

    total_val = Decimal(line_value).quantize(Decimal("0.01"))
    prices_map = known_unit_prices or {}

    if len(items) == 1:
        name, qty = items[0]
        unit_p = (
            (total_val / qty).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if qty > 0 else total_val
        )
        return [
            {
                "product_name": name,
                "quantity": qty.quantize(Decimal("0.001")),
                "unit_price": unit_p,
                "line_total": total_val,
            }
        ]

    expected_weights: list[Decimal] = []
    for name, qty in items:
        base_p = prices_map.get(name) or Decimal("0.00")
        w = (qty * base_p) if base_p > 0 else qty
        expected_weights.append(w)

    sum_weights = sum(expected_weights, Decimal("0.00"))
    if sum_weights <= 0:
        expected_weights = [qty for _, qty in items]
        sum_weights = sum(expected_weights, Decimal("0.00"))

    result: list[dict[str, Any]] = []
    allocated = Decimal("0.00")
    for idx, (name, qty) in enumerate(items):
        if idx == len(items) - 1:
            part_total = (total_val - allocated).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        else:
            ratio = expected_weights[idx] / sum_weights
            part_total = (total_val * ratio).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            allocated += part_total
        unit_p = (
            (part_total / qty).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if qty > 0
            else part_total
        )
        result.append(
            {
                "product_name": name,
                "quantity": qty.quantize(Decimal("0.001")),
                "unit_price": unit_p,
                "line_total": part_total,
            }
        )
    return result


def inspect_workbook(
    filename: str,
    content: bytes,
    target_sheet: str | None = None,
    *,
    include_hidden_sheets: bool = False,
    selected_hidden_sheets: list[str] | set[str] | None = None,
) -> dict[str, Any]:
    """
    Inspecciona un archivo .xlsx o .csv:
    1. Lee todas las hojas visibles (y ocultas solo si se solicitan explícitamente).
    2. Detecta automáticamente la fila de encabezado en las primeras 15 filas.
    3. Auto-mapea las columnas usando sinónimos comerciales.
    4. Extrae previsualización de las primeras 3 filas de datos.
    """
    if not filename:
        raise HTTPException(status_code=422, detail="Nombre de archivo requerido.")
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=422,
            detail=f"Extensión '{ext}' no soportada. Solo se admiten archivos .xlsx y .csv.",
        )
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="El archivo supera el límite de 5 MB.")

    sheets: list[str] = []
    hidden_sheets: list[str] = []
    raw_matrix: list[list[Any]] = []

    if ext == ".csv":
        sheets = ["Hoja Principal"]
        from app.imports.batch_importer import read_csv_matrix

        raw_matrix = read_csv_matrix(content)[: MAX_SCAN_ROWS + 10]
        selected_sheet = sheets[0]
    else:
        if not content.startswith(b"PK\x03\x04"):
            raise HTTPException(
                status_code=422, detail="El archivo no es un Excel válido (firma ZIP inválida)."
            )
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as zf:
                total_uncompressed = sum(info.file_size for info in zf.infolist())
                if total_uncompressed > 25 * 1024 * 1024:
                    raise HTTPException(
                        status_code=422, detail="Archivo Excel excede límite descomprimido."
                    )
        except zipfile.BadZipFile as exc:
            raise HTTPException(status_code=422, detail="Archivo XLSX corrupto.") from exc

        wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        all_sheetnames = list(wb.sheetnames)
        if not all_sheetnames:
            wb.close()
            raise HTTPException(status_code=422, detail="El libro de Excel no contiene hojas.")

        selected_hidden_norm = {
            normalize_text(str(x)) for x in (selected_hidden_sheets or []) if str(x).strip()
        }
        visible_sheets = [
            s for s in all_sheetnames if getattr(wb[s], "sheet_state", "visible") == "visible"
        ]
        hidden_sheets = [
            s for s in all_sheetnames if getattr(wb[s], "sheet_state", "visible") != "visible"
        ]
        sheets = [
            s
            for s in all_sheetnames
            if s in visible_sheets
            or include_hidden_sheets
            or normalize_text(s) in selected_hidden_norm
            or (target_sheet and s == target_sheet)
        ]
        if not sheets:
            sheets = all_sheetnames

        def _read_ws_head(ws_obj) -> list[list[Any]]:
            mat: list[list[Any]] = []
            for row_idx, row in enumerate(ws_obj.iter_rows(values_only=True), start=1):
                mat.append(list(row))
                if row_idx >= MAX_SCAN_ROWS + 10:
                    break
            return mat

        if target_sheet and target_sheet in all_sheetnames:
            selected_sheet = target_sheet
            raw_matrix = _read_ws_head(wb[selected_sheet])
        else:
            selected_sheet = sheets[0]
            best_cand_score = -1.0
            for cand in sheets:
                cand_mat = _read_ws_head(wb[cand])
                if _is_ignored_sheet(cand, cand_mat):
                    continue
                cand_idx, _c, _pm, _sm, _mt = _detect_sheet_header_and_maps(cand_mat)
                if cand_idx >= 0:
                    selected_sheet = cand
                    raw_matrix = cand_mat
                    break
                if best_cand_score < 0:
                    selected_sheet = cand
                    raw_matrix = cand_mat
                    best_cand_score = 0.0
            if not raw_matrix:
                raw_matrix = _read_ws_head(wb[selected_sheet])
        wb.close()

    # Detección inteligente de fila de encabezados en las primeras 15 filas
    best_row_idx = 0
    best_score = -1.0
    col_offset = 0
    best_headers: list[str] = []

    for row_idx, row in enumerate(raw_matrix[:MAX_SCAN_ROWS]):
        offset, block_headers = _extract_contiguous_header_block(row)
        if len(block_headers) < 2:
            continue
        score, _pm, _sm, _mt = _score_header_block(block_headers, offset, require_numeric_col=False)
        if score > best_score:
            best_score = score
            best_row_idx = row_idx
            col_offset = offset
            best_headers = block_headers

    if not best_headers:
        for row_idx, row in enumerate(raw_matrix):
            offset, block_headers = _extract_contiguous_header_block(row)
            if block_headers:
                best_row_idx = row_idx
                col_offset = offset
                best_headers = block_headers
                break

    columns = [h if h else f"Columna_{i + 1}" for i, h in enumerate(best_headers)]

    p_map_rel, s_map_rel, meta = _map_columns_from_headers(columns, col_offset=0)
    idx_to_col = dict(enumerate(columns))

    sales_mapping: dict[str, str | None] = {
        "occurred_at": idx_to_col[s_map_rel["occurred_at"]] if "occurred_at" in s_map_rel else None,
        "product": idx_to_col[p_map_rel["name"]] if "name" in p_map_rel else None,
        "payment_method": (
            idx_to_col[s_map_rel["payment_method"]] if "payment_method" in s_map_rel else None
        ),
        "total": idx_to_col[s_map_rel["line_total"]] if "line_total" in s_map_rel else None,
    }
    sale_hits = sum(
        1 for k in ("occurred_at", "payment_method", "line_total", "quantity_sold") if k in s_map_rel
    )
    has_catalog_core = "cost_price" in p_map_rel and "initial_stock" in p_map_rel
    is_sales_sheet = (
        "occurred_at" in s_map_rel or "payment_method" in s_map_rel or "line_total" in s_map_rel
    ) or (
        (
            sale_hits >= 2
            or any(
                kw in normalize_text(selected_sheet)
                for kw in ("venta", "flujo", "factur", "sale", "pos")
            )
        )
        and not has_catalog_core
    )

    if is_sales_sheet and not sales_mapping["total"] and "unit_price" in s_map_rel:
        up_idx = s_map_rel["unit_price"]
        up_hdr = normalize_text(columns[up_idx])
        if "unitario" not in up_hdr and "unit" not in up_hdr:
            sales_mapping["total"] = columns[up_idx]

    suggested_mapping: dict[str, str | None] = {
        field: idx_to_col[p_map_rel[field]] if field in p_map_rel else None
        for field in (
            "vat_rate",
            "sku",
            "name",
            "category",
            "cost_price",
            "sale_price",
            "initial_stock",
            "min_stock",
            "unit",
        )
    }
    if is_sales_sheet:
        for field in ("sku", "vat_rate", "cost_price", "initial_stock", "min_stock"):
            mapped_col = suggested_mapping.get(field)
            if mapped_col and normalize_text(mapped_col) in ("valor", "total", "fecha", "metodo_pago"):
                suggested_mapping[field] = None
        if (
            not meta.get("has_explicit_stock_col")
            and sales_mapping.get("total")
            and suggested_mapping.get("sale_price") == sales_mapping["total"]
        ):
            suggested_mapping["sale_price"] = None

    # Extraer previsualización de 3 filas posteriores al encabezado
    sample_rows: list[dict[str, Any]] = []
    data_rows = raw_matrix[best_row_idx + 1 : best_row_idx + 6]

    for d_row in data_rows:
        slice_row = d_row[col_offset : col_offset + len(columns)]
        if not any(c is not None and str(c).strip() for c in slice_row):
            continue
        row_dict: dict[str, Any] = {}
        for c_idx, col_name in enumerate(columns):
            val = slice_row[c_idx] if c_idx < len(slice_row) else ""
            if isinstance(val, datetime):
                row_dict[col_name] = val.strftime("%Y-%m-%d")
            else:
                row_dict[col_name] = "" if val is None else str(val).strip()
        sample_rows.append(row_dict)
        if len(sample_rows) >= 3:
            break

    return {
        "filename": filename,
        "sheets": sheets,
        "hidden_sheets": hidden_sheets,
        "selected_sheet": selected_sheet,
        "sheet_kind": "sales" if is_sales_sheet else "products",
        "header_row_index": best_row_idx + 1,  # 1-indexed para humanos
        "col_offset": col_offset,
        "columns": columns,
        "suggested_mapping": suggested_mapping,
        "sales_mapping": sales_mapping,
        "sample_rows": sample_rows,
    }


def parse_mapped_workbook_products(
    filename: str,
    content: bytes,
    mapping: dict[str, str],
    sheet_name: str | None = None,
    header_row_index: int = 1,
    require_vat: bool = False,
) -> list[dict[str, Any]]:
    """
    Lee el archivo completo aplicando el mapeo de columnas del usuario o inferido.
    Auto-genera SKU consecutivo si la columna de SKU no fue mapeada o viene vacía.
    Formatea y valida precios y existencias en COP.
    """
    ext = Path(filename).suffix.lower()
    inspect_workbook(filename, content, target_sheet=sheet_name)
    raw_rows: list[list[Any]] = []

    if ext == ".csv":
        from app.imports.batch_importer import read_csv_matrix

        raw_rows = read_csv_matrix(content)
    else:
        wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        sheets = list(wb.sheetnames)
        target = sheet_name if (sheet_name and sheet_name in sheets) else sheets[0]
        ws = wb[target]
        for row in ws.iter_rows():
            raw_rows.append([_excel_value(c) for c in row])
        wb.close()

    if len(raw_rows) < header_row_index:
        return []

    header_cells = raw_rows[header_row_index - 1]
    col_to_idx: dict[str, int] = {}
    for idx, c in enumerate(header_cells):
        col_str = _clean_header_label(c)
        if col_str and col_str not in col_to_idx:
            col_to_idx[col_str] = idx

    # Invertir mapeo: field -> col_idx
    field_to_idx: dict[str, int] = {}
    for field, col_name in mapping.items():
        clean_col = _clean_header_label(col_name)
        if col_name and col_name in col_to_idx:
            field_to_idx[field] = col_to_idx[col_name]
        elif clean_col and clean_col in col_to_idx:
            field_to_idx[field] = col_to_idx[clean_col]

    parsed_products: list[dict[str, Any]] = []
    auto_idx_by_name_key: dict[str, int] = {}
    auto_sku_counter = 1

    def get_val(row: list[Any], field: str) -> str:
        if field in field_to_idx:
            idx = field_to_idx[field]
            if idx < len(row) and row[idx] is not None:
                return str(row[idx]).strip() if field == "vat_rate" else _clean_header_label(row[idx])
        return ""

    for row_num, row_data in enumerate(raw_rows[header_row_index:], start=header_row_index + 1):
        if not any(c is not None and _clean_header_label(c) for c in row_data):
            continue

        # Saltar encabezados repetidos en bloques apilados dentro de la misma hoja
        _off, blk_hdrs = _extract_contiguous_header_block(row_data)
        if len(blk_hdrs) >= 2:
            sc_h, _pm, _sm, _mt = _score_header_block(blk_hdrs, _off)
            if sc_h >= 4.0:
                continue

        raw_name = get_val(row_data, "name")
        if not raw_name or _is_ignored_summary_row(raw_name):
            continue

        raw_sku = get_val(row_data, "sku")
        is_auto_sku = False
        if not raw_sku:
            is_auto_sku = True
            raw_sku = f"AUTO-{auto_idx_by_name_key.get(normalize_text(raw_name), auto_sku_counter):04d}"

        category = get_val(row_data, "category") or "General"
        unit = normalize_unit_of_measure(get_val(row_data, "unit") or "und")

        def read_number(raw: str, field: str, precision: str, row_number: int) -> Decimal:
            try:
                cleaned_input = raw.replace("COP", "").replace("$", "").replace(" ", "")
                if cleaned_input and not re.fullmatch(r"-?\d+(?:[.,]\d+)*", cleaned_input):
                    raise ValueError("Texto mezclado con números")
                if raw and raw != "-" and not re.search(r"\d", raw):
                    raise ValueError("Valor no numérico")
                normalized = clean_currency_or_number_string(raw)
                if (
                    precision == "0.001"
                    and "," in cleaned_input
                    and "." not in cleaned_input
                    and cleaned_input.count(",") == 1
                ):
                    normalized = cleaned_input.replace(",", ".")
                number = Decimal(normalized).quantize(Decimal(precision))
                if not number.is_finite() or number < 0:
                    raise ValueError("Valor negativo o no finito")
                return number
            except (InvalidOperation, ValueError, TypeError) as exc:
                raise HTTPException(
                    status_code=422,
                    detail=f"Fila {row_number}: {field} debe ser un número válido no negativo.",
                ) from exc

        cost_dec = read_number(get_val(row_data, "cost_price"), "cost_price", "0.01", row_num)
        sale_dec = read_number(get_val(row_data, "sale_price"), "sale_price", "0.01", row_num)
        stock_dec = read_number(get_val(row_data, "initial_stock"), "initial_stock", "0.001", row_num)
        min_stock_dec = read_number(get_val(row_data, "min_stock"), "min_stock", "0.001", row_num)
        vat_dec = _vat_percentage(
            get_val(row_data, "vat_rate"), row_num, default=None if require_vat else "19.00"
        )

        name_key = normalize_text(raw_name)
        if is_auto_sku and name_key in auto_idx_by_name_key:
            existing_pos = auto_idx_by_name_key[name_key]
            existing_item = parsed_products[existing_pos]
            existing_item["initial_stock"] = (existing_item["initial_stock"] + stock_dec).quantize(
                Decimal("0.001")
            )
            if existing_item["cost_price"] == Decimal("0.00") and cost_dec > 0:
                existing_item["cost_price"] = cost_dec
            if existing_item["sale_price"] == Decimal("0.00") and sale_dec > 0:
                existing_item["sale_price"] = sale_dec
            continue

        if is_auto_sku:
            raw_sku = f"AUTO-{auto_sku_counter:04d}"
            auto_sku_counter += 1
            auto_idx_by_name_key[name_key] = len(parsed_products)

        parsed_products.append(
            {
                "sku": raw_sku.upper()[:64],
                "name": raw_name[:180],
                "category": category[:90],
                "unit": unit[:20],
                "cost_price": cost_dec,
                "sale_price": sale_dec,
                "vat_rate": vat_dec,
                "initial_stock": stock_dec,
                "min_stock": min_stock_dec,
                "row_number": row_num,
            }
        )

        if len(parsed_products) > MAX_ROWS_LIMIT:
            raise HTTPException(status_code=422, detail="El archivo supera el límite de 20.000 filas.")

    return parsed_products


UNIFIED_SALE_SYNONYMS: dict[str, list[str]] = {
    "sale_number": [
        "sale_number",
        "factura",
        "recibo",
        "comprobante",
        "nro_venta",
        "numero_venta",
        "ticket",
        "pedido",
        "orden",
        "referencia_venta",
    ],
    "occurred_at": [
        "occurred_at",
        "fecha",
        "fecha_venta",
        "fec_venta",
        "fecha_hora",
        "date",
        "dia",
    ],
    "quantity_sold": [
        "cantidad_vendida",
        "unidades_vendidas",
        "qty_sold",
        "vendido",
        "vendidas",
        "cant_vendida",
        "ventas",
        "und_vendidas",
        "u_vendidas",
        "quantity",
        "cantidad",
        "cant",
    ],
    "unit_price": [
        "unit_price",
        "precio_unitario",
        "precio_venta",
        "precio",
        "valor_unitario",
        "pvp",
        "valor",
    ],
    "line_total": [
        "total",
        "total_venta",
        "subtotal",
        "monto",
        "importe",
        "valor_total",
        "neto",
    ],
    "customer_label": [
        "customer_label",
        "cliente",
        "customer",
        "comprador",
        "razon_social",
    ],
    "payment_method": [
        "payment_method",
        "medio_pago",
        "metodo_pago",
        "forma_pago",
        "pago",
    ],
    "discount": [
        "discount",
        "descuento",
        "dcto",
    ],
}

_PAYMENT_ALIASES: dict[str, str] = {
    "efectivo": "cash",
    "cash": "cash",
    "contado": "cash",
    "tarjeta": "card",
    "card": "card",
    "debito": "card",
    "datafono": "card",
    "transferencia": "transfer",
    "transfer": "transfer",
    "nequi": "transfer",
    "daviplata": "transfer",
    "pse": "transfer",
    "bancolombia": "transfer",
    "credito": "credit",
    "credit": "credit",
    "fiado": "credit",
}


def _match_synonyms(norm_header: str, candidates: list[str]) -> bool:
    return norm_header in candidates or any(
        norm_header == syn or norm_header.startswith(syn + "_") or norm_header.endswith("_" + syn)
        for syn in candidates
    )


def _normalize_unified_decimal(raw_val: Any, precision: str = "0.01", default: str = "0") -> Decimal:
    if raw_val is None:
        return Decimal(default).quantize(Decimal(precision))
    s = str(raw_val).strip()
    if not s or s.lower() in ("none", "null", "nan", "-"):
        return Decimal(default).quantize(Decimal(precision))
    cleaned_input = s.replace("COP", "").replace("$", "").replace(" ", "")
    if not re.fullmatch(r"-?\d+(?:[.,]\d+)*", cleaned_input):
        return Decimal(default).quantize(Decimal(precision))
    normalized = clean_currency_or_number_string(s)
    if (
        precision == "0.001"
        and "," in cleaned_input
        and "." not in cleaned_input
        and cleaned_input.count(",") == 1
    ):
        normalized = cleaned_input.replace(",", ".")
    try:
        dec = Decimal(normalized).quantize(Decimal(precision))
        return dec if dec.is_finite() and dec >= 0 else Decimal(default).quantize(Decimal(precision))
    except (InvalidOperation, ValueError):
        return Decimal(default).quantize(Decimal(precision))


def _normalize_unified_date(raw_val: Any) -> str:
    if raw_val is None:
        return ""
    if isinstance(raw_val, datetime):
        return raw_val.strftime("%Y-%m-%d")
    if isinstance(raw_val, date):
        return raw_val.isoformat()
    text = str(raw_val).strip()
    if not text:
        return ""
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%Y/%m/%d", "%d-%m-%Y", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(text[:19], fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(text).date().isoformat()
    except ValueError:
        return ""


def _normalize_payment(raw_val: Any) -> str:
    norm = normalize_text(str(raw_val or ""))
    return _PAYMENT_ALIASES.get(norm, "cash")


def _clean_unified_text(raw_val: Any, max_len: int = 180) -> str:
    s = re.sub(r"\s+", " ", str(raw_val or "").replace("\xa0", " ")).strip()
    while s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        s = s[1:].strip()
    return s[:max_len].strip()


def _is_blocked_derived_col(norm: str) -> bool:
    """Excluye columnas de ganancia/margen y repartos numéricos para no confundirlas con precio o costo."""
    if not norm:
        return True
    if norm in _PROFIT_AND_DERIVED_HEADERS:
        return True
    if re.fullmatch(r"\d+", norm) or re.match(r"^\d+(?:_|$)", norm):
        return True
    return any(
        norm == tok or norm.startswith(tok + "_") or norm.endswith("_" + tok)
        for tok in ("ganancia", "utilidad", "margen", "profit", "rentabilidad")
    )


def _has_cost_header_token(norm: str) -> bool:
    tokens = set(norm.split("_"))
    return any(tok in tokens for tok in _COST_HEADER_TOKENS)


def _matches_synonym_list(norm: str, candidates: list[str], exact_only: bool) -> bool:
    if exact_only:
        return norm in candidates
    return any(norm.startswith(syn + "_") or norm.endswith("_" + syn) for syn in candidates)


def _map_columns_from_headers(
    columns: list[str], col_offset: int = 0
) -> tuple[dict[str, int], dict[str, int], dict[str, Any]]:
    """
    Asigna columnas de catálogo y ventas con exclusividad estricta y prioridad:
    - 'Valor compra' / 'Costo' jamás puede asignarse a precio de venta ni total.
    - 'Ganancia' / repartos numéricos nunca entran como precio/costo/cantidad.
    - 'stock' / 'existencias' tienen prioridad sobre 'cantidad' para stock inicial.
    - 'Ventas' (plural) se asigna a cantidad vendida; 'Venta' (singular) a precio de venta.
    """
    norm_cols = [(col_offset + i, normalize_text(col)) for i, col in enumerate(columns)]
    prod_idx: dict[str, int] = {}
    sale_idx: dict[str, int] = {}
    assigned_prod: set[int] = set()
    meta: dict[str, Any] = {
        "has_explicit_stock_col": False,
        "has_explicit_qty_sold_col": False,
        "lot_qty_idx": None,
    }

    field_candidates: dict[str, list[str]] = {
        "cost_price": ["cost_price", *SYNONYMS_MAP["cost_price"]],
        "sale_price": _PRIMARY_SALE_PRICE_SYNONYMS,
        "vat_rate": ["vat_rate", *SYNONYMS_MAP["vat_rate"]],
        "name": ["name", *SYNONYMS_MAP["name"]],
        "sku": ["sku", *SYNONYMS_MAP["sku"]],
        "category": ["category", *SYNONYMS_MAP["category"]],
        "unit": ["unit", *SYNONYMS_MAP["unit"]],
        "min_stock": ["min_stock", *SYNONYMS_MAP["min_stock"]],
    }
    product_order = (
        "cost_price",
        "sale_price",
        "vat_rate",
        "name",
        "sku",
        "category",
        "unit",
        "min_stock",
    )

    for exact_only in (True, False):
        for field in product_order:
            if field in prod_idx:
                continue
            syns = field_candidates[field]
            for abs_i, norm in norm_cols:
                if abs_i in assigned_prod or _is_blocked_derived_col(norm):
                    continue
                if field == "cost_price":
                    pass
                elif field in ("sale_price", "vat_rate", "min_stock") and _has_cost_header_token(norm):
                    continue
                if _matches_synonym_list(norm, syns, exact_only):
                    prod_idx[field] = abs_i
                    assigned_prod.add(abs_i)
                    break

    if "sale_price" not in prod_idx:
        for abs_i, norm in norm_cols:
            if abs_i in assigned_prod or _is_blocked_derived_col(norm) or _has_cost_header_token(norm):
                continue
            if norm == "valor" or norm.startswith("valor_") or norm.endswith("_valor"):
                prod_idx["sale_price"] = abs_i
                assigned_prod.add(abs_i)
                break

    for exact_only in (True, False):
        if "initial_stock" in prod_idx:
            break
        for abs_i, norm in norm_cols:
            if abs_i in assigned_prod or _is_blocked_derived_col(norm) or _has_cost_header_token(norm):
                continue
            if _matches_synonym_list(norm, list(_EXPLICIT_STOCK_SYNONYMS), exact_only):
                prod_idx["initial_stock"] = abs_i
                meta["has_explicit_stock_col"] = True
                assigned_prod.add(abs_i)
                break

    for abs_i, norm in norm_cols:
        if _matches_synonym_list(norm, list(_FALLBACK_QTY_SYNONYMS), True) or _matches_synonym_list(
            norm, list(_FALLBACK_QTY_SYNONYMS), False
        ):
            meta["lot_qty_idx"] = abs_i
            if "initial_stock" not in prod_idx and abs_i not in assigned_prod:
                prod_idx["initial_stock"] = abs_i
                assigned_prod.add(abs_i)
            break

    non_sale_cols = {
        prod_idx[f]
        for f in ("sku", "name", "category", "unit", "cost_price", "vat_rate", "min_stock")
        if f in prod_idx
    }
    if meta["has_explicit_stock_col"] and "initial_stock" in prod_idx:
        non_sale_cols.add(prod_idx["initial_stock"])

    explicit_sold_syns = [
        "cantidad_vendida",
        "unidades_vendidas",
        "qty_sold",
        "vendido",
        "vendidas",
        "cant_vendida",
        "ventas",
        "und_vendidas",
        "u_vendidas",
    ]
    assigned_sale_cols: set[int] = set()
    sale_core_fields = (
        "occurred_at",
        "sale_number",
        "customer_label",
        "payment_method",
        "discount",
        "line_total",
    )

    for exact_only in (True, False):
        for field in sale_core_fields:
            if field in sale_idx:
                continue
            syns = [field, *UNIFIED_SALE_SYNONYMS[field]]
            for abs_i, norm in norm_cols:
                if (
                    abs_i in assigned_sale_cols
                    or abs_i in non_sale_cols
                    or _is_blocked_derived_col(norm)
                ):
                    continue
                if field in ("line_total", "discount") and _has_cost_header_token(norm):
                    continue
                if _matches_synonym_list(norm, syns, exact_only):
                    sale_idx[field] = abs_i
                    assigned_sale_cols.add(abs_i)
                    break

    for exact_only in (True, False):
        if "quantity_sold" in sale_idx:
            break
        for abs_i, norm in norm_cols:
            if abs_i in assigned_sale_cols or abs_i in non_sale_cols or _is_blocked_derived_col(norm):
                continue
            if _matches_synonym_list(norm, explicit_sold_syns, exact_only):
                sale_idx["quantity_sold"] = abs_i
                meta["has_explicit_qty_sold_col"] = True
                assigned_sale_cols.add(abs_i)
                break

    if "quantity_sold" not in sale_idx and not meta["has_explicit_stock_col"]:
        for exact_only in (True, False):
            if "quantity_sold" in sale_idx:
                break
            for abs_i, norm in norm_cols:
                if (
                    abs_i in assigned_sale_cols
                    or abs_i in non_sale_cols
                    or _is_blocked_derived_col(norm)
                ):
                    continue
                if _matches_synonym_list(norm, ["quantity", "cantidad", "cant"], exact_only):
                    sale_idx["quantity_sold"] = abs_i
                    assigned_sale_cols.add(abs_i)
                    break

    for exact_only in (True, False):
        if "unit_price" in sale_idx:
            break
        for abs_i, norm in norm_cols:
            if abs_i in assigned_sale_cols or abs_i in non_sale_cols or _is_blocked_derived_col(norm):
                continue
            if _has_cost_header_token(norm):
                continue
            if _matches_synonym_list(norm, ["unit_price", *_PRIMARY_SALE_PRICE_SYNONYMS], exact_only):
                sale_idx["unit_price"] = abs_i
                assigned_sale_cols.add(abs_i)
                break

    if "unit_price" not in sale_idx:
        for abs_i, norm in norm_cols:
            if abs_i in assigned_sale_cols or abs_i in non_sale_cols or _is_blocked_derived_col(norm):
                continue
            if _has_cost_header_token(norm):
                continue
            if norm == "valor" or norm.startswith("valor_") or norm.endswith("_valor"):
                sale_idx["unit_price"] = abs_i
                break

    return prod_idx, sale_idx, meta


def _score_header_block(
    block_headers: list[str],
    col_offset: int,
    *,
    require_numeric_col: bool = True,
) -> tuple[float, dict[str, int], dict[str, int], dict[str, Any]]:
    """Evalúa si una fila corresponde a un encabezado comercial válido."""
    if len(block_headers) < 2:
        return -1.0, {}, {}, {}
    p_map, s_map, meta = _map_columns_from_headers(block_headers, col_offset)
    has_item_id = "name" in p_map or "sku" in p_map
    has_commercial_value = any(k in p_map for k in ("cost_price", "sale_price", "initial_stock")) or any(
        k in s_map for k in ("line_total", "quantity_sold", "unit_price")
    )
    if require_numeric_col and (not has_item_id or not has_commercial_value):
        return -1.0, p_map, s_map, meta

    all_exact = {
        *(k for k in SYNONYMS_MAP),
        *(s for vals in SYNONYMS_MAP.values() for s in vals),
        *(k for k in UNIFIED_SALE_SYNONYMS),
        *(s for vals in UNIFIED_SALE_SYNONYMS.values() for s in vals),
        *_PROFIT_AND_DERIVED_HEADERS,
    }
    score = 0.0
    for cell_txt in block_headers:
        norm = normalize_text(cell_txt)
        if not norm:
            continue
        if norm in all_exact:
            score += 3.0
        elif any(norm.startswith(s + "_") or norm.endswith("_" + s) for s in all_exact):
            score += 1.0
        elif re.search(r"[a-zA-Z]", norm):
            score += 0.2
    return score, p_map, s_map, meta


def _detect_sheet_header_and_maps(
    raw_rows: list[list[Any]],
) -> tuple[int, list[str], dict[str, int], dict[str, int], dict[str, Any]]:
    best_idx = -1
    best_score = -1.0
    best_headers: list[str] = []
    best_p_map: dict[str, int] = {}
    best_s_map: dict[str, int] = {}
    best_meta: dict[str, Any] = {}

    for idx, row in enumerate(raw_rows[:MAX_SCAN_ROWS]):
        offset, block_headers = _extract_contiguous_header_block(row)
        score, p_map, s_map, meta = _score_header_block(block_headers, offset, require_numeric_col=True)
        if score >= 4.0 and score > best_score:
            best_score = score
            best_idx = idx
            best_headers = block_headers
            best_p_map = p_map
            best_s_map = s_map
            best_meta = meta

    if best_idx < 0:
        return -1, [], {}, {}, {}
    columns = [h if h else f"Columna_{i + 1}" for i, h in enumerate(best_headers)]
    return best_idx, columns, best_p_map, best_s_map, best_meta


def _is_ignored_summary_row(raw_text: str) -> bool:
    norm = normalize_text(raw_text)
    if not norm:
        return True
    if norm in IGNORED_ROW_TERMS or norm in ("articulo", "producto", "nombre", "descripcion"):
        return True
    if re.fullmatch(
        r"(?:mes_de_)?(?:enero|febrero|marzo|abril|mayo|junio|julio|agosto|se[pt]*iembre|octubre|noviembre|diciembre)(?:_\d{4})?",
        norm,
    ):
        return True
    return any(
        norm.startswith(prefix)
        for prefix in ("total_", "resumen_", "utilidad_", "pago_vale", "pago_juan", "gastos_")
    )


def analyze_unified_workbook(
    filename: str,
    content: bytes,
    *,
    include_hidden_sheets: bool = False,
    selected_hidden_sheets: list[str] | set[str] | None = None,
    existing_skus: set[str] | None = None,
) -> dict[str, Any]:
    """
    Analizador unificado 100% determinista para cualquier Excel (.xlsx) o CSV.
    - Desambigua Valor compra vs Venta vs Ganancia vs Ventas vs stock.
    - Soporta múltiples tablas apiladas, filas repetidas, continuaciones vacías y grupos de variantes.
    - Omite hojas ocultas por defecto salvo selección explícita, y genera SKUs temáticos (TEC-001, MAQ-001, etc.).
    """
    if not filename:
        raise HTTPException(status_code=422, detail="Nombre de archivo requerido.")
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=422,
            detail=f"Extensión '{ext}' no soportada. Solo se admiten archivos .xlsx y .csv.",
        )
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="El archivo supera el límite de 5 MB.")

    selected_hidden_norm = {
        normalize_text(str(x)) for x in (selected_hidden_sheets or []) if str(x).strip()
    }
    visible_sheets: list[str] = []
    hidden_sheets: list[str] = []
    active_hidden_sheets: list[str] = []
    sheets_matrices: list[tuple[str, list[list[Any]]]] = []
    if ext == ".csv":
        from app.imports.batch_importer import read_csv_matrix

        visible_sheets.append("Hoja Principal")
        sheets_matrices.append(("Hoja Principal", read_csv_matrix(content)))
    else:
        if not content.startswith(b"PK\x03\x04"):
            raise HTTPException(
                status_code=422, detail="El archivo no es un Excel válido (firma ZIP inválida)."
            )
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as zf:
                if sum(info.file_size for info in zf.infolist()) > 25 * 1024 * 1024:
                    raise HTTPException(
                        status_code=422, detail="Archivo XLSX excede límite descomprimido."
                    )
        except zipfile.BadZipFile as exc:
            raise HTTPException(status_code=422, detail="Archivo XLSX corrupto.") from exc

        wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        if not wb.sheetnames:
            wb.close()
            raise HTTPException(status_code=422, detail="El libro de Excel no contiene hojas.")
        for s_name in wb.sheetnames:
            ws = wb[s_name]
            is_hidden = getattr(ws, "sheet_state", "visible") != "visible"
            if is_hidden:
                hidden_sheets.append(s_name)
                if not include_hidden_sheets and normalize_text(s_name) not in selected_hidden_norm:
                    continue
                active_hidden_sheets.append(s_name)
            else:
                visible_sheets.append(s_name)
            matrix: list[list[Any]] = []
            for row in ws.iter_rows():
                matrix.append([_excel_value(c) for c in row])
                if len(matrix) > MAX_ROWS_LIMIT + MAX_SCAN_ROWS:
                    break
            sheets_matrices.append((s_name, matrix))
        wb.close()

    products_by_key: dict[str, dict[str, Any]] = {}
    name_to_key: dict[str, str] = {}
    seen_canonical: dict[str, str] = {}
    unit_price_samples: dict[str, list[Decimal]] = defaultdict(list)
    cost_price_samples: dict[str, list[Decimal]] = defaultdict(list)
    unit_pair_samples: dict[str, list[tuple[Decimal, Decimal]]] = defaultdict(list)
    units_sold_by_name: dict[str, Decimal] = defaultdict(Decimal)
    pending_structured_rows: list[dict[str, Any]] = []
    pending_sale_rows: list[dict[str, Any]] = []
    existing_skus_upper = {str(s).strip().upper() for s in (existing_skus or set()) if str(s).strip()}
    prefix_seq: dict[str, int] = defaultdict(lambda: 1)
    sale_seq = 1

    def cell(row: list[Any], idx_map: dict[str, int], key: str) -> Any:
        i = idx_map.get(key)
        if i is None or i >= len(row):
            return None
        return row[i]

    def register_product(
        *,
        sku_raw: str,
        name_raw: str,
        category: str,
        unit: str,
        cost_price: Decimal,
        sale_price: Decimal,
        vat_rate: Decimal | None,
        initial_stock: Decimal,
        min_stock: Decimal,
        sheet_name: str,
        accumulate_stock: bool = False,
        stock_is_remaining: bool = False,
    ) -> dict[str, Any]:
        clean_name = canonicalize_product_name(name_raw, seen_canonical)
        clean_sku = _clean_unified_text(sku_raw, 64).upper()
        name_key = normalize_text(clean_name)

        if clean_sku and clean_sku in products_by_key:
            prod = products_by_key[clean_sku]
            if accumulate_stock:
                prod["initial_stock"] = (prod["initial_stock"] + initial_stock).quantize(
                    Decimal("0.001")
                )
            elif prod["initial_stock"] == Decimal("0.000") and initial_stock > 0:
                prod["initial_stock"] = initial_stock
            if prod["cost_price"] == Decimal("0.00") and cost_price > 0:
                prod["cost_price"] = cost_price
            if prod["sale_price"] == Decimal("0.00") and sale_price > 0:
                prod["sale_price"] = sale_price
            if stock_is_remaining:
                prod["stock_is_remaining"] = True
            return prod
        if not clean_sku and name_key and name_key in name_to_key:
            prod = products_by_key[name_to_key[name_key]]
            if accumulate_stock:
                prod["initial_stock"] = (prod["initial_stock"] + initial_stock).quantize(
                    Decimal("0.001")
                )
            if prod["cost_price"] == Decimal("0.00") and cost_price > 0:
                prod["cost_price"] = cost_price
            if prod["sale_price"] == Decimal("0.00") and sale_price > 0:
                prod["sale_price"] = sale_price
            if stock_is_remaining:
                prod["stock_is_remaining"] = True
            return prod

        inferred_category, sku_prefix = infer_category_and_sku_prefix(
            clean_name or name_raw,
            category,
            sheet_name,
            filename,
        )
        is_auto_sku = not clean_sku
        if is_auto_sku:
            seq = prefix_seq[sku_prefix]
            while (
                f"{sku_prefix}-{seq:03d}" in products_by_key
                or f"{sku_prefix}-{seq:03d}" in existing_skus_upper
            ):
                seq += 1
            clean_sku = f"{sku_prefix}-{seq:03d}"
            prefix_seq[sku_prefix] = seq + 1

        prod_entry = {
            "sku": clean_sku,
            "sku_auto": is_auto_sku,
            "name": clean_name or clean_sku,
            "category": _clean_unified_text(inferred_category, 90) or "General",
            "unit": normalize_unit_of_measure(unit),
            "cost_price": cost_price,
            "sale_price": sale_price,
            "vat_rate": vat_rate if vat_rate is not None else Decimal("0.00"),
            "vat_explicit": vat_rate is not None,
            "initial_stock": initial_stock,
            "min_stock": min_stock,
            "sheet_name": sheet_name,
            "stock_is_remaining": stock_is_remaining,
        }
        products_by_key[clean_sku] = prod_entry
        if name_key:
            name_to_key[name_key] = clean_sku
        return prod_entry

    def configure_block_flags(
        sheet_label: str,
        hdr_row: list[Any],
        p_map: dict[str, int],
        s_map: dict[str, int],
        meta: dict[str, Any],
    ) -> tuple[bool, bool, bool]:
        norm_sheet = normalize_text(sheet_label)
        is_sale_sheet_name = bool(
            re.search(
                r"(?:^|_)(ventas?|flujo|factur\w*|sales?|pos|pedidos?|historial|comprobantes?)(?:$|_)",
                norm_sheet,
            )
        )
        has_explicit_stock = bool(meta.get("has_explicit_stock_col"))
        has_explicit_sold = bool(meta.get("has_explicit_qty_sold_col"))

        if (
            "line_total" not in s_map
            and "quantity_sold" not in s_map
            and "unit_price" in s_map
            and "cost_price" not in p_map
            and not has_explicit_stock
            and (
                is_sale_sheet_name
                or any(k in s_map for k in ("occurred_at", "payment_method", "sale_number"))
            )
        ):
            up_idx = s_map["unit_price"]
            up_hdr = normalize_text(hdr_row[up_idx]) if up_idx < len(hdr_row) else ""
            if "unitario" not in up_hdr and "unit" not in up_hdr:
                s_map["line_total"] = s_map.pop("unit_price")
                if p_map.get("sale_price") == up_idx:
                    p_map.pop("sale_price", None)

        explicit_sale_col = any(
            k in s_map
            for k in ("occurred_at", "sale_number", "customer_label", "payment_method", "line_total")
        )
        has_sales = bool(
            ("quantity_sold" in s_map or "line_total" in s_map)
            and (
                has_explicit_sold
                or explicit_sale_col
                or (is_sale_sheet_name and "cost_price" not in p_map and not has_explicit_stock)
            )
        )
        has_products = bool(
            ("name" in p_map or "sku" in p_map)
            and (
                not has_sales
                or "initial_stock" in p_map
                or "cost_price" in p_map
                or "min_stock" in p_map
            )
        )
        if (
            has_sales
            and not has_explicit_sold
            and not has_explicit_stock
            and is_sale_sheet_name
            and "cost_price" not in p_map
            and "min_stock" not in p_map
        ):
            p_map.pop("initial_stock", None)
            has_products = False

        is_structured_catalog = bool(
            has_products
            and (
                "cost_price" in p_map
                or has_explicit_stock
                or has_explicit_sold
                or "min_stock" in p_map
                or not has_sales
            )
        )
        return has_sales, has_products, is_structured_catalog

    for sheet_name, matrix in sheets_matrices:
        if not matrix or _is_ignored_sheet(sheet_name, matrix):
            continue
        hdr_idx, _cols, p_map, s_map, meta = _detect_sheet_header_and_maps(matrix)
        if hdr_idx < 0 or (not p_map and not s_map):
            continue

        has_sales, has_products, is_structured_catalog = configure_block_flags(
            sheet_name, matrix[hdr_idx], p_map, s_map, meta
        )

        for row_idx in range(hdr_idx + 1, len(matrix)):
            row = matrix[row_idx]
            _off, cand_headers = _extract_contiguous_header_block(row)
            if len(cand_headers) >= 2:
                sc_h, cand_p, cand_s, cand_meta = _score_header_block(
                    cand_headers, _off, require_numeric_col=True
                )
                if sc_h >= 4.0:
                    p_map, s_map, meta = cand_p, cand_s, cand_meta
                    has_sales, has_products, is_structured_catalog = configure_block_flags(
                        sheet_name, row, p_map, s_map, meta
                    )
                    continue

            relevant_cells = [
                row[i]
                for i in set(p_map.values()) | set(s_map.values())
                if i < len(row) and row[i] is not None and _clean_header_label(row[i])
            ]
            if not relevant_cells:
                continue

            raw_name_text = _clean_unified_text(cell(row, p_map, "name"), 180)
            raw_sku = _clean_unified_text(cell(row, p_map, "sku"), 64).upper()
            if not raw_name_text and not raw_sku:
                continue
            if _is_ignored_summary_row(raw_name_text or raw_sku):
                continue

            cost_val = _normalize_unified_decimal(cell(row, p_map, "cost_price"), "0.01", "0")
            price_raw = cell(row, p_map, "sale_price")
            if price_raw is None:
                price_raw = cell(row, s_map, "unit_price")
            sale_price_val = _normalize_unified_decimal(price_raw, "0.01", "0")
            if (
                not raw_sku
                and cost_val == Decimal("0.00")
                and sale_price_val == Decimal("0.00")
                and _normalize_unified_decimal(cell(row, p_map, "initial_stock"), "0.001", "0")
                == Decimal("0.000")
                and _normalize_unified_decimal(cell(row, s_map, "quantity_sold"), "0.001", "0")
                == Decimal("0.000")
                and _normalize_unified_decimal(cell(row, s_map, "line_total"), "0.01", "0")
                == Decimal("0.00")
            ):
                continue
            vat_raw = cell(row, p_map, "vat_rate")
            vat_val = (
                _vat_percentage(vat_raw, row_idx + 1)
                if vat_raw is not None and str(vat_raw).strip()
                else None
            )
            min_stock_val = _normalize_unified_decimal(cell(row, p_map, "min_stock"), "0.001", "2")
            cat_val = _clean_header_label(cell(row, p_map, "category")) or "General"
            unit_val = _clean_header_label(cell(row, p_map, "unit")) or "und"
            has_explicit_stock = bool(meta.get("has_explicit_stock_col"))
            has_explicit_sold = bool(meta.get("has_explicit_qty_sold_col"))

            if has_products and is_structured_catalog:
                prices_are_unit = True
                if has_explicit_stock:
                    stock_val = _normalize_unified_decimal(
                        cell(row, p_map, "initial_stock"), "0.001", "0"
                    )
                else:
                    raw_qty_cell = cell(row, p_map, "initial_stock")
                    raw_qty_str = _clean_header_label(raw_qty_cell)
                    if "initial_stock" not in p_map:
                        stock_val = Decimal("0.000")
                    elif not raw_qty_str:
                        stock_val = (
                            Decimal("1.000")
                            if (cost_val > 0 or sale_price_val > 0)
                            else Decimal("0.000")
                        )
                    else:
                        stock_val = _normalize_unified_decimal(raw_qty_cell, "0.001", "0")
                        if stock_val > Decimal("1.000") and stock_val == stock_val.to_integral_value():
                            n_expect = int(stock_val) - 1
                            prices_are_unit = False
                            if n_expect >= 1:
                                next_rows: list[list[Any]] = []
                                for nxt_r in matrix[row_idx + 1 : row_idx + 1 + n_expect]:
                                    nxt_off, nxt_hdr = _extract_contiguous_header_block(nxt_r)
                                    if len(nxt_hdr) >= 2 and (
                                        _score_header_block(nxt_hdr, nxt_off)[0] >= 4.0
                                    ):
                                        break
                                    if not any(
                                        nxt_r[i] is not None and _clean_header_label(nxt_r[i])
                                        for i in set(p_map.values())
                                        if i < len(nxt_r)
                                    ):
                                        break
                                    next_rows.append(nxt_r)

                                if next_rows:
                                    first_nxt = next_rows[0]
                                    nxt_name_0 = _clean_unified_text(cell(first_nxt, p_map, "name"), 180)
                                    nxt_qty_0 = _clean_header_label(
                                        cell(first_nxt, p_map, "initial_stock")
                                    )
                                    nxt_cost_0 = _normalize_unified_decimal(
                                        cell(first_nxt, p_map, "cost_price"), "0.01", "0"
                                    )
                                    nxt_sale_0 = _normalize_unified_decimal(
                                        cell(first_nxt, p_map, "sale_price"), "0.01", "0"
                                    )
                                    if (
                                        not nxt_name_0
                                        and not nxt_qty_0
                                        and nxt_cost_0 == cost_val
                                        and nxt_sale_0 == sale_price_val
                                    ):
                                        prices_are_unit = True
                                    elif len(next_rows) == n_expect and all(
                                        _clean_unified_text(cell(nr, p_map, "name"), 180)
                                        and not _clean_header_label(cell(nr, p_map, "initial_stock"))
                                        and (
                                            _normalize_unified_decimal(
                                                cell(nr, p_map, "cost_price"), "0.01", "0"
                                            )
                                            > 0
                                            or _normalize_unified_decimal(
                                                cell(nr, p_map, "sale_price"), "0.01", "0"
                                            )
                                            > 0
                                        )
                                        for nr in next_rows
                                    ):
                                        stock_val = Decimal("1.000")
                                        prices_are_unit = True

                canon_name_row = canonicalize_product_name(raw_name_text or raw_sku, seen_canonical)
                name_key_row = normalize_text(canon_name_row)
                if prices_are_unit or has_explicit_stock or stock_val <= Decimal("1.000"):
                    if cost_val > 0 and sale_price_val > 0 and name_key_row:
                        unit_pair_samples[name_key_row].append((cost_val, sale_price_val))
                    if cost_val > 0 and canon_name_row:
                        cost_price_samples[canon_name_row].append(cost_val)
                    if sale_price_val > 0 and canon_name_row:
                        unit_price_samples[canon_name_row].append(sale_price_val)

                pending_structured_rows.append(
                    {
                        "sku_raw": raw_sku,
                        "name_raw": raw_name_text or raw_sku,
                        "canon_name": canon_name_row,
                        "name_key": name_key_row,
                        "category": cat_val,
                        "unit": unit_val,
                        "cost_val": cost_val,
                        "sale_price_val": sale_price_val,
                        "vat_val": vat_val,
                        "stock_val": stock_val,
                        "min_stock_val": min_stock_val,
                        "sheet_name": sheet_name,
                        "prices_are_unit": prices_are_unit,
                        "has_explicit_stock": has_explicit_stock,
                        "stock_is_remaining": bool(has_explicit_stock and has_sales),
                    }
                )
            elif has_products:
                stock_val = (
                    _normalize_unified_decimal(cell(row, p_map, "initial_stock"), "0.001", "0")
                    if "initial_stock" in p_map
                    else Decimal("0.000")
                )
                prod_entry = register_product(
                    sku_raw=raw_sku,
                    name_raw=raw_name_text,
                    category=cat_val,
                    unit=unit_val,
                    cost_price=cost_val,
                    sale_price=sale_price_val,
                    vat_rate=vat_val,
                    initial_stock=stock_val,
                    min_stock=min_stock_val,
                    sheet_name=sheet_name,
                )
                if cost_val > 0:
                    cost_price_samples[prod_entry["name"]].append(cost_val)
                if sale_price_val > 0:
                    unit_price_samples[prod_entry["name"]].append(sale_price_val)

            if has_sales:
                qty_col_val = _normalize_unified_decimal(cell(row, s_map, "quantity_sold"), "0.001", "0")
                total_cell = _normalize_unified_decimal(cell(row, s_map, "line_total"), "0.01", "0")
                discount_val = _normalize_unified_decimal(cell(row, s_map, "discount"), "0.01", "0")

                if is_structured_catalog or has_explicit_sold:
                    if qty_col_val <= 0:
                        continue
                    canon_single = canonicalize_product_name(raw_name_text or raw_sku, seen_canonical)
                    parts: list[tuple[str, Decimal]] = [(canon_single, qty_col_val)]
                    is_structured_sale = True
                else:
                    parts = _split_raw_product_combo_items(raw_name_text or raw_sku, seen_canonical)
                    is_structured_sale = False
                    if not parts:
                        continue
                    if len(parts) == 1 and qty_col_val > 0:
                        parts = [(parts[0][0], qty_col_val)]

                unit_p_explicit = sale_price_val if sale_price_val > 0 else Decimal("0.00")
                if total_cell > 0 and not is_structured_sale:
                    line_val = total_cell
                elif len(parts) == 1 and unit_p_explicit > 0:
                    line_val = max(
                        Decimal("0.00"),
                        (parts[0][1] * unit_p_explicit - discount_val).quantize(Decimal("0.01")),
                    )
                elif total_cell > 0:
                    line_val = total_cell
                else:
                    continue

                if line_val <= 0 and qty_col_val <= 0:
                    continue

                if len(parts) == 1:
                    cname, cqty = parts[0]
                    if cqty > 0 and line_val > 0:
                        implied_u = (line_val / cqty).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                        unit_price_samples[cname].append(implied_u)

                sale_ref = (
                    _clean_unified_text(cell(row, s_map, "sale_number"), 64) or f"EXC-{sale_seq:04d}"
                )
                sale_seq += 1
                pending_sale_rows.append(
                    {
                        "sale_reference": sale_ref,
                        "occurred_at": _normalize_unified_date(cell(row, s_map, "occurred_at")),
                        "raw_text": raw_name_text or raw_sku,
                        "forced_qty": qty_col_val if len(parts) == 1 and qty_col_val > 0 else None,
                        "is_structured_sale": is_structured_sale,
                        "stock_is_remaining": bool(has_explicit_stock and has_sales),
                        "line_value": line_val,
                        "discount": discount_val,
                        "customer_label": _clean_unified_text(
                            cell(row, s_map, "customer_label") or "Cliente Mostrador", 80
                        )
                        or "Cliente Mostrador",
                        "payment_method": _normalize_payment(cell(row, s_map, "payment_method")),
                        "sheet_name": sheet_name,
                        "sku_hint": raw_sku if len(parts) == 1 else "",
                        "cost_val": cost_val,
                        "vat_val": vat_val,
                        "min_stock_val": min_stock_val,
                        "cat_val": cat_val,
                        "unit_val": unit_val,
                    }
                )

    # Normalizar filas de catálogo con precios de lote (N * costo/venta unitario) y consolidar catálogo
    for srow in pending_structured_rows:
        r_cost = srow["cost_val"]
        r_sale = srow["sale_price_val"]
        r_qty = srow["stock_val"]
        if (
            not srow["prices_are_unit"]
            and not srow["has_explicit_stock"]
            and r_qty > Decimal("1.000")
            and r_qty == r_qty.to_integral_value()
            and srow["name_key"] in unit_pair_samples
        ):
            samples = unit_pair_samples[srow["name_key"]]
            med_c = Decimal(str(statistics.median([float(c) for c, _ in samples])))
            med_s = Decimal(str(statistics.median([float(s) for _, s in samples])))
            if med_c > 0 and med_s > 0:
                ratio_c = (r_cost / r_qty) / med_c
                ratio_s = (r_sale / r_qty) / med_s
                if Decimal("0.90") <= ratio_c <= Decimal("1.10") and Decimal(
                    "0.90"
                ) <= ratio_s <= Decimal("1.10"):
                    r_cost = (r_cost / r_qty).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                    r_sale = (r_sale / r_qty).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        prod_entry = register_product(
            sku_raw=srow["sku_raw"],
            name_raw=srow["name_raw"],
            category=srow["category"],
            unit=srow["unit"],
            cost_price=r_cost,
            sale_price=r_sale,
            vat_rate=srow["vat_val"],
            initial_stock=r_qty,
            min_stock=srow["min_stock_val"],
            sheet_name=srow["sheet_name"],
            accumulate_stock=True,
            stock_is_remaining=srow["stock_is_remaining"],
        )
        if r_cost > 0:
            cost_price_samples[prod_entry["name"]].append(r_cost)
        if r_sale > 0:
            unit_price_samples[prod_entry["name"]].append(r_sale)

    def _pick_representative_price(samples: list[Decimal]) -> Decimal | None:
        if not samples:
            return None
        counts = Counter(samples)
        top_freq = counts.most_common(1)[0][1]
        modes = [val for val, cnt in counts.items() if cnt == top_freq]
        if len(modes) == 1:
            return modes[0]
        return Decimal(str(statistics.median([float(x) for x in samples]))).quantize(Decimal("0.01"))

    # Calcular precios unitarios sugeridos por producto (venta y costo representativos)
    known_unit_prices: dict[str, Decimal] = {}
    for p_name, samples in unit_price_samples.items():
        rep = _pick_representative_price(samples)
        if rep is not None:
            known_unit_prices[p_name] = rep

    known_cost_prices: dict[str, Decimal] = {}
    for p_name, samples in cost_price_samples.items():
        rep = _pick_representative_price(samples)
        if rep is not None:
            known_cost_prices[p_name] = rep

    # Pasada 2: descomponer cada venta (combos en flujo simple o línea directa en catálogo)
    sales_list: list[dict[str, Any]] = []
    total_sales_acc = Decimal("0.00")

    for pending in pending_sale_rows:
        raw_for_parse = pending["raw_text"]
        if pending.get("is_structured_sale") and pending["forced_qty"] is not None:
            canon_only = canonicalize_product_name(raw_for_parse, seen_canonical)
            qty_dec = Decimal(pending["forced_qty"]).quantize(Decimal("0.001"))
            line_t = Decimal(pending["line_value"]).quantize(Decimal("0.01"))
            unit_p = (
                (line_t / qty_dec).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                if qty_dec > 0
                else line_t
            )
            items = [
                {
                    "product_name": canon_only,
                    "quantity": qty_dec,
                    "unit_price": unit_p,
                    "line_total": line_t,
                }
            ]
        elif pending["forced_qty"] is not None:
            canon_only = canonicalize_product_name(raw_for_parse, seen_canonical)
            items = parse_product_cell_and_combos(
                f"{canon_only} x{pending['forced_qty']}",
                pending["line_value"],
                known_unit_prices,
                seen_canonical,
            )
        else:
            items = parse_product_cell_and_combos(
                raw_for_parse,
                pending["line_value"],
                known_unit_prices,
                seen_canonical,
            )
        if not items:
            continue

        resolved_items: list[dict[str, Any]] = []
        summary_parts: list[str] = []
        for it in items:
            p_name = it["product_name"]
            base_sug = known_unit_prices.get(p_name, it["unit_price"])
            prod_entry = register_product(
                sku_raw=pending["sku_hint"] if len(items) == 1 else "",
                name_raw=p_name,
                category=pending["cat_val"],
                unit=pending["unit_val"],
                cost_price=pending["cost_val"],
                sale_price=base_sug,
                vat_rate=pending["vat_val"],
                initial_stock=Decimal("0.000"),
                min_stock=pending["min_stock_val"],
                sheet_name=pending["sheet_name"],
            )
            units_sold_by_name[prod_entry["name"]] += it["quantity"]
            q_fmt = (
                str(int(it["quantity"]))
                if it["quantity"] == it["quantity"].to_integral_value()
                else str(it["quantity"])
            )
            summary_parts.append(f"{prod_entry['name']} x{q_fmt}")
            resolved_items.append(
                {
                    "sku": prod_entry["sku"],
                    "product_name": prod_entry["name"],
                    "quantity": str(it["quantity"]),
                    "unit_price": str(it["unit_price"]),
                    "line_total": str(it["line_total"]),
                    "from_remaining_stock_sheet": bool(pending.get("stock_is_remaining")),
                }
            )

        total_sales_acc += pending["line_value"]
        first_item = resolved_items[0]
        sales_list.append(
            {
                "sale_reference": pending["sale_reference"],
                "occurred_at": pending["occurred_at"],
                "sku": first_item["sku"],
                "product_name": first_item["product_name"],
                "products_summary": " + ".join(summary_parts),
                "quantity": first_item["quantity"],
                "unit_price": first_item["unit_price"],
                "unit_cost": str(products_by_key[first_item["sku"]]["cost_price"]),
                "vat_rate": str(products_by_key[first_item["sku"]]["vat_rate"]),
                "discount": str(pending["discount"]),
                "line_total": str(pending["line_value"]),
                "customer_label": pending["customer_label"],
                "payment_method": pending["payment_method"],
                "sheet_name": pending["sheet_name"],
                "from_remaining_stock_sheet": bool(pending.get("stock_is_remaining")),
                "items": resolved_items,
            }
        )

    serialized_products = []
    for p in products_by_key.values():
        suggested_sale_p = known_unit_prices.get(p["name"], p["sale_price"])
        if suggested_sale_p > 0:
            p["sale_price"] = suggested_sale_p
        suggested_cost_p = known_cost_prices.get(p["name"], p["cost_price"])
        if suggested_cost_p > 0:
            p["cost_price"] = suggested_cost_p
        sold_total = units_sold_by_name.get(p["name"], Decimal("0.000"))
        serialized_products.append(
            {
                **p,
                "cost_price": str(p["cost_price"]),
                "sale_price": str(p["sale_price"]),
                "vat_rate": str(p["vat_rate"]),
                "vat_explicit": p["vat_explicit"],
                "initial_stock": str(p["initial_stock"]),
                "min_stock": str(p["min_stock"]),
                "stock_is_remaining": bool(p.get("stock_is_remaining")),
                "units_sold": str(sold_total.quantize(Decimal("0.001"))),
            }
        )

    total_str = str(total_sales_acc.quantize(Decimal("0.01")))
    return {
        "filename": filename,
        "sheets": [name for name, _ in sheets_matrices],
        "visible_sheets": visible_sheets,
        "hidden_sheets": hidden_sheets,
        "selected_hidden_sheets": active_hidden_sheets,
        "include_hidden_sheets": include_hidden_sheets,
        "products_count": len(serialized_products),
        "sales_count": len(sales_list),
        "total_sales_cop": total_str,
        "summary_text": (
            f"Análisis de tu archivo completado: Se encontraron {len(serialized_products)} productos "
            f"y {len(sales_list)} ventas registradas"
        ),
        "products": serialized_products,
        "sales": sales_list,
    }
