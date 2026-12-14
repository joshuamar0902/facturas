"""Parser de CFDI 3.3 / 4.0 (facturas electrónicas del SAT)."""
from datetime import datetime
from decimal import Decimal, InvalidOperation

from defusedxml import ElementTree as ET  # protege contra XXE / XML bombs


class CFDIError(Exception):
    pass


IMPUESTOS = {"001": "ISR", "002": "IVA", "003": "IEPS"}
TIPOS = {"I": "Ingreso", "E": "Egreso", "T": "Traslado", "N": "Nómina", "P": "Pago"}


def _local(tag: str) -> str:
    return tag.split("}")[-1]


def _child(node, name):
    if node is None:
        return None
    for c in node:
        if _local(c.tag) == name:
            return c
    return None


def _children(node, name):
    if node is None:
        return []
    return [c for c in node if _local(c.tag) == name]


def _dec(value) -> Decimal:
    try:
        d = Decimal(str(value).strip() if value not in (None, "") else "0")
        return d if d.is_finite() else Decimal("0")
    except (InvalidOperation, ValueError):
        return Decimal("0")


def _fecha(value: str):
    """Convierte '2024-01-15T10:30:00' a datetime; si no se puede, regresa el texto."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.strip()[:19])
    except ValueError:
        return value


def _attr(node, name, default=""):
    return node.attrib.get(name, default) if node is not None else default


def parse_cfdi(content: bytes, filename: str = "") -> dict:
    try:
        root = ET.fromstring(content)
    except Exception as e:  # defusedxml lanza varios tipos
        raise CFDIError(f"{filename}: XML inválido ({type(e).__name__})")

    if _local(root.tag) != "Comprobante":
        raise CFDIError(f"{filename}: no es un CFDI (falta nodo Comprobante)")

    a = root.attrib
    emisor = _child(root, "Emisor")
    receptor = _child(root, "Receptor")

    # UUID del Timbre Fiscal Digital
    tfd = _child(_child(root, "Complemento"), "TimbreFiscalDigital")
    uuid = _attr(tfd, "UUID").upper()
    fecha_timbrado = _fecha(_attr(tfd, "FechaTimbrado"))

    # Impuestos a nivel comprobante
    tras = {"IVA": Decimal("0"), "IEPS": Decimal("0"), "ISR": Decimal("0")}
    ret = {"IVA": Decimal("0"), "ISR": Decimal("0"), "IEPS": Decimal("0")}
    imp = _child(root, "Impuestos")
    for n in _children(_child(imp, "Traslados"), "Traslado"):
        k = IMPUESTOS.get(n.attrib.get("Impuesto", ""))
        if k:
            tras[k] += _dec(n.attrib.get("Importe"))
    for n in _children(_child(imp, "Retenciones"), "Retencion"):
        k = IMPUESTOS.get(n.attrib.get("Impuesto", ""))
        if k:
            ret[k] += _dec(n.attrib.get("Importe"))

    conceptos = []
    for c in _children(_child(root, "Conceptos"), "Concepto"):
        ca = c.attrib
        conceptos.append({
            "UUID": uuid,
            "ClaveProdServ": ca.get("ClaveProdServ", ""),
            "NoIdentificacion": ca.get("NoIdentificacion", ""),
            "Cantidad": _dec(ca.get("Cantidad")),
            "ClaveUnidad": ca.get("ClaveUnidad", ""),
            "Unidad": ca.get("Unidad", ""),
            "Descripcion": ca.get("Descripcion", ""),
            "ValorUnitario": _dec(ca.get("ValorUnitario")),
            "Importe": _dec(ca.get("Importe")),
            "Descuento": _dec(ca.get("Descuento")),
        })

    tipo = a.get("TipoDeComprobante", "")
    tipo_cambio = _dec(a.get("TipoCambio") or "1") or Decimal("1")
    total = _dec(a.get("Total"))

    return {
        "Archivo": filename,
        "Version": a.get("Version", a.get("version", "")),
        "UUID": uuid,
        "Serie": a.get("Serie", ""),
        "Folio": a.get("Folio", ""),
        "Fecha": _fecha(a.get("Fecha", "")),
        "FechaTimbrado": fecha_timbrado,
        "Tipo": f"{tipo} - {TIPOS[tipo]}" if tipo in TIPOS else tipo,
        "RFC Emisor": _attr(emisor, "Rfc"),
        "Nombre Emisor": _attr(emisor, "Nombre"),
        "Regimen Emisor": _attr(emisor, "RegimenFiscal"),
        "RFC Receptor": _attr(receptor, "Rfc"),
        "Nombre Receptor": _attr(receptor, "Nombre"),
        "UsoCFDI": _attr(receptor, "UsoCFDI"),
        "FormaPago": a.get("FormaPago", ""),
        "MetodoPago": a.get("MetodoPago", ""),
        "Moneda": a.get("Moneda", ""),
        "TipoCambio": tipo_cambio,
        "SubTotal": _dec(a.get("SubTotal")),
        "Descuento": _dec(a.get("Descuento")),
        "IVA Trasladado": tras["IVA"],
        "IEPS Trasladado": tras["IEPS"],
        "IVA Retenido": ret["IVA"],
        "ISR Retenido": ret["ISR"],
        "Total": total,
        "Total MXN": (total * tipo_cambio).quantize(Decimal("0.01")),
        "_tipo": tipo,
        "_conceptos": conceptos,
    }
