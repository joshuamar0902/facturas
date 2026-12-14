"""Genera el Excel y el resumen (KPIs) según las hojas que permite cada plan."""
import io
from collections import defaultdict
from datetime import datetime
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

AZUL = "1E40AF"
HEADER_FONT = Font(bold=True, color="FFFFFF")
TOTAL_FILL = PatternFill("solid", fgColor="DBEAFE")
TOP_BORDER = Border(top=Side(style="medium", color=AZUL))
MONEY = '"$"#,##0.00;[Red]-"$"#,##0.00'
DATE = "yyyy-mm-dd hh:mm"
INT = "#,##0"
MONEY_COLS = {"SubTotal", "Descuento", "IVA Trasladado", "IEPS Trasladado",
              "IVA Retenido", "ISR Retenido", "Total", "Total MXN", "ValorUnitario",
              "Importe", "Total facturado"}
INT_COLS = {"Facturas"}
DATE_COLS = {"Fecha", "FechaTimbrado"}


def _cell_value(v):
    return float(v) if isinstance(v, Decimal) else v


def _sheet(ws, rows, columns, table_name, totals=True):
    """Escribe una tabla de Excel con estilo, filtros y fila de totales que respeta filtros."""
    ws.append(columns)
    for r in rows:
        ws.append([_cell_value(r.get(c, "")) for c in columns])
    last = len(rows) + 1

    for i, col in enumerate(columns, 1):
        letter = get_column_letter(i)
        fmt = MONEY if col in MONEY_COLS else DATE if col in DATE_COLS else INT if col in INT_COLS else None
        if fmt:
            for cell in ws[letter][1:last]:
                cell.number_format = fmt
        sample = [len(str(c.value or "")) for c in ws[letter][1:min(last, 300)]]
        width = max([len(col) + 4] + [s + 2 for s in sample])
        if col in DATE_COLS:
            width = 18
        ws.column_dimensions[letter].width = min(width, 48)

    ref = f"A1:{get_column_letter(len(columns))}{last}"
    tabla = Table(displayName=table_name, ref=ref)
    tabla.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
    ws.add_table(tabla)
    for cell in ws[1]:
        cell.font = HEADER_FONT
        cell.alignment = Alignment(vertical="center")
    ws.row_dimensions[1].height = 22
    ws.freeze_panes = "A2"

    if totals:
        tr = last + 1
        ws.cell(row=tr, column=1, value="TOTALES (filtrados)")
        for i, col in enumerate(columns, 1):
            c = ws.cell(row=tr, column=i)
            if col in MONEY_COLS - {"ValorUnitario"} or col in INT_COLS:
                L = get_column_letter(i)
                c.value = f"=SUBTOTAL(109,{L}2:{L}{last})"
                c.number_format = INT if col in INT_COLS else MONEY
            c.font = Font(bold=True, color=AZUL)
            c.fill = TOTAL_FILL
            c.border = TOP_BORDER


def _neto(f) -> Decimal:
    """Ingresos suman, egresos (notas de crédito) restan, pagos/nómina/traslado no cuentan."""
    if f["_tipo"] == "E":
        return -f["Total MXN"]
    if f["_tipo"] in ("I", ""):
        return f["Total MXN"]
    return Decimal("0")


def _mes(f) -> str:
    fecha = f["Fecha"]
    if isinstance(fecha, datetime):
        return fecha.strftime("%Y-%m")
    return str(fecha or "")[:7] or "Sin fecha"


def _agrupa(facturas, key_fn, key_names):
    agg = defaultdict(lambda: {"Facturas": 0, "SubTotal": Decimal("0"), "IVA Trasladado": Decimal("0"),
                               "IVA Retenido": Decimal("0"), "ISR Retenido": Decimal("0"),
                               "Total MXN": Decimal("0")})
    for f in facturas:
        g = agg[key_fn(f)]
        g["Facturas"] += 1
        for k in ("SubTotal", "IVA Trasladado", "IVA Retenido", "ISR Retenido"):
            g[k] += f[k] * f["TipoCambio"]
        g["Total MXN"] += f["Total MXN"]
    rows = []
    for k, v in agg.items():
        k = k if isinstance(k, tuple) else (k,)
        rows.append({**dict(zip(key_names, k)), **v})
    return rows


def build_workbook(facturas: list[dict], sheets: list[str], watermark: bool,
                   site_name: str = "", site_url: str = "") -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Facturas"
    cols = [k for k in facturas[0] if not k.startswith("_")]
    _sheet(ws, facturas, cols, "Facturas")

    if "conceptos" in sheets:
        conceptos = [c for f in facturas for c in f["_conceptos"]]
        if conceptos:
            _sheet(wb.create_sheet("Conceptos"), conceptos, list(conceptos[0].keys()), "Conceptos")

    resumen_cols = ["Facturas", "SubTotal", "IVA Trasladado", "IVA Retenido", "ISR Retenido", "Total MXN"]
    if "resumen" in sheets:
        rows = _agrupa(facturas, lambda f: (f["RFC Emisor"], f["Nombre Emisor"]), ["RFC Emisor", "Nombre Emisor"])
        rows.sort(key=lambda r: r["Total MXN"], reverse=True)
        _sheet(wb.create_sheet("Por RFC emisor"), rows, ["RFC Emisor", "Nombre Emisor"] + resumen_cols, "PorRFC")

        rows = _agrupa(facturas, _mes, ["Mes"])
        rows.sort(key=lambda r: r["Mes"])
        _sheet(wb.create_sheet("Por mes"), rows, ["Mes"] + resumen_cols, "PorMes")

        rows = _agrupa(facturas, lambda f: f["Tipo"] or "Sin tipo", ["Tipo"])
        _sheet(wb.create_sheet("Por tipo"), rows, ["Tipo"] + resumen_cols, "PorTipo")

    if watermark:
        info = wb.create_sheet("Info")
        info["A1"] = f"Generado gratis con {site_name or 'CFDI a Excel'}"
        info["A1"].font = Font(bold=True, size=14, color=AZUL)
        info["A2"] = "Pásate a Pro para obtener las hojas de Conceptos, resumen por RFC, por mes y por tipo."
        if site_url:
            info["A3"] = site_url
            info["A3"].hyperlink = site_url
            info["A3"].font = Font(color="2563EB", underline="single")
        info.column_dimensions["A"].width = 95

    wb.properties.creator = site_name or "CFDI a Excel"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def summarize(facturas: list[dict]) -> dict:
    """KPIs que el navegador muestra después de convertir."""
    d0 = Decimal("0")
    fx = lambda f, k: f[k] * f["TipoCambio"]  # noqa: E731
    por_tipo = defaultdict(int)
    for f in facturas:
        por_tipo[f["Tipo"] or "Sin tipo"] += 1

    emisores = _agrupa(facturas, lambda f: (f["RFC Emisor"], f["Nombre Emisor"]), ["rfc", "nombre"])
    emisores.sort(key=lambda r: r["Total MXN"], reverse=True)

    fechas = sorted(f["Fecha"] for f in facturas if isinstance(f["Fecha"], datetime))
    monedas = sorted({f["Moneda"] for f in facturas if f["Moneda"]})
    r2 = lambda d: float(d.quantize(Decimal("0.01")))  # noqa: E731

    return {
        "facturas": len(facturas),
        "subtotal": r2(sum((fx(f, "SubTotal") for f in facturas), d0)),
        "iva_trasladado": r2(sum((fx(f, "IVA Trasladado") for f in facturas), d0)),
        "iva_retenido": r2(sum((fx(f, "IVA Retenido") for f in facturas), d0)),
        "isr_retenido": r2(sum((fx(f, "ISR Retenido") for f in facturas), d0)),
        "neto": r2(sum((_neto(f) for f in facturas), d0)),
        "por_tipo": dict(por_tipo),
        "top_emisores": [{"rfc": e["rfc"], "nombre": e["nombre"] or e["rfc"], "facturas": e["Facturas"],
                          "total": r2(e["Total MXN"])} for e in emisores[:6]],
        "desde": fechas[0].date().isoformat() if fechas else None,
        "hasta": fechas[-1].date().isoformat() if fechas else None,
        "monedas": monedas,
        "conceptos": sum(len(f["_conceptos"]) for f in facturas),
    }
