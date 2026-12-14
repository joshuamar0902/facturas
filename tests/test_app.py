import base64
import io
import os
import zipfile
from pathlib import Path

os.environ["PRO_KEYS"] = "llave_pro_test"
os.environ["DB_PATH"] = ":memory:"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from openpyxl import load_workbook  # noqa: E402

import main  # noqa: E402
from cfdi_parser import CFDIError, parse_cfdi  # noqa: E402
from accounts import AccountStore  # noqa: E402
from usage_store import UsageStore  # noqa: E402

EJ = Path(__file__).parent.parent / "static" / "ejemplos"
XMLS = {p.name: p.read_bytes() for p in EJ.glob("*.xml")}
PRO = {"X-API-Key": "llave_pro_test"}


@pytest.fixture(autouse=True)
def fresh_usage(monkeypatch):
    monkeypatch.setattr(main, "usage", UsageStore(":memory:"))
    monkeypatch.setattr(main, "accounts", AccountStore(":memory:"))
    main._intentos.clear()


@pytest.fixture
def client():
    return TestClient(main.app)


def files_payload(names):
    return [("archivos", (n, XMLS[n], "text/xml")) for n in names]


# ------------------------------------------------------------------ parser
def test_parse_honorarios():
    f = parse_cfdi(XMLS["ingreso-honorarios.xml"], "h.xml")
    assert f["UUID"] == "5F2A1C3E-7B44-4D0A-9E61-2B8F0C9D91C0"
    assert f["Tipo"] == "I - Ingreso"
    assert float(f["ISR Retenido"]) == 1000.0
    assert float(f["IVA Retenido"]) == 1066.67
    assert float(f["IVA Trasladado"]) == 1600.0
    assert len(f["_conceptos"]) == 1


def test_parse_dolares_total_mxn():
    f = parse_cfdi(XMLS["ingreso-dolares.xml"])
    assert f["Moneda"] == "USD"
    assert float(f["Total MXN"]) == 20010.0


def test_parse_rechaza_no_cfdi():
    with pytest.raises(CFDIError):
        parse_cfdi(b"<hola/>", "x.xml")
    with pytest.raises(CFDIError):
        parse_cfdi(b"no es xml", "x.xml")


def test_parse_bloquea_xxe():
    xxe = b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY x SYSTEM "file:///etc/passwd">]><Comprobante>&x;</Comprobante>'
    with pytest.raises(CFDIError):
        parse_cfdi(xxe, "xxe.xml")


# ------------------------------------------------------------------ páginas
@pytest.mark.parametrize("path", list(main.PAGES))
def test_paginas(client, path):
    r = client.get(path)
    assert r.status_code == 200
    assert "{{" not in r.text, "quedó un token sin reemplazar"


def test_seo_files(client):
    assert "Sitemap:" in client.get("/robots.txt").text
    assert "/guias/que-es-el-uuid" in client.get("/sitemap.xml").text
    assert client.get("/healthz").json() == {"ok": True}
    assert client.get("/no-existe").status_code == 404


# ------------------------------------------------------------------ API
def test_convertir_gratis(client):
    r = client.post("/api/convertir", files=files_payload(XMLS))
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["resumen"]["facturas"] == 3
    # neto = 9533.33 + 20010.00 - 580.00
    assert d["resumen"]["neto"] == pytest.approx(28963.33)
    assert d["hojas"] == ["facturas"]
    wb = load_workbook(io.BytesIO(base64.b64decode(d["excel_b64"])))
    assert wb.sheetnames == ["Facturas", "Info"]
    assert client.get("/api/plan").json()["usados_hoy"] == 3


def test_convertir_pro_zip_y_xlsx(client):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for n, data in XMLS.items():
            z.writestr(f"mes/{n}", data)
        z.writestr("leeme.txt", "hola")
    r = client.post("/api/convertir?formato=xlsx", headers=PRO,
                    files=[("archivos", ("nov.zip", buf.getvalue(), "application/zip"))])
    assert r.status_code == 200, r.text
    assert r.headers["x-procesados"] == "3"
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == ["Facturas", "Conceptos", "Por RFC emisor", "Por mes", "Por tipo"]


def test_zip_es_pro(client):
    r = client.post("/api/convertir", files=[("archivos", ("a.zip", b"PK", "application/zip"))])
    assert r.status_code == 402


def test_zip_invalido(client):
    r = client.post("/api/convertir", headers=PRO, files=[("archivos", ("a.zip", b"basura", "application/zip"))])
    assert r.status_code == 400


def test_duplicados(client):
    n = "nota-credito.xml"
    r = client.post("/api/convertir", files=[("archivos", (n, XMLS[n])), ("archivos", ("copia.xml", XMLS[n]))])
    d = r.json()
    assert d["resumen"]["facturas"] == 1
    assert "duplicado" in d["errores"][0]


def test_limite_diario(client, monkeypatch):
    monkeypatch.setitem(main.PLANS["gratis"], "diario", 4)
    assert client.post("/api/convertir", files=files_payload(XMLS)).status_code == 200
    r = client.post("/api/convertir", files=files_payload(XMLS))
    assert r.status_code == 429
    assert "te quedan 1" in r.json()["detail"]


def test_ningun_valido(client):
    r = client.post("/api/convertir", files=[("archivos", ("x.xml", b"<a/>"))])
    assert r.status_code == 422


def test_llave_invalida(client):
    d = client.get("/api/plan", headers={"X-API-Key": "nope"}).json()
    assert d["plan"] == "gratis" and d["llave_valida"] is False
    assert client.get("/api/plan", headers=PRO).json()["plan"] == "pro"


# ------------------------------------------------------------------ cuentas
def registrar(client, email="ana@despacho.mx", password="secreta123"):
    return client.post("/api/cuenta/registro", json={"email": email, "password": password, "nombre": "Ana López"})


def test_registro_login_logout(client):
    r = registrar(client)
    assert r.status_code == 200, r.text
    assert main.SESSION_COOKIE in r.cookies
    d = client.get("/api/plan").json()
    assert d["usuario"]["email"] == "ana@despacho.mx" and d["plan"] == "gratis"
    assert client.get("/api/cuenta").json()["nombre"] == "Ana López"

    assert client.post("/api/cuenta/salir").status_code == 200
    client.cookies.clear()
    assert client.get("/api/cuenta").status_code == 401
    assert client.get("/api/plan").json()["usuario"] is None

    assert client.post("/api/cuenta/entrar", json={"email": "ANA@despacho.mx", "password": "mala"}).status_code == 401
    assert client.post("/api/cuenta/entrar", json={"email": "ANA@despacho.mx", "password": "secreta123"}).status_code == 200
    assert client.get("/api/cuenta").status_code == 200


def test_registro_validaciones(client):
    assert registrar(client, email="no-es-correo").status_code == 400
    assert registrar(client, password="corta").status_code == 400
    assert registrar(client).status_code == 200
    client.cookies.clear()
    r = registrar(client)
    assert r.status_code == 400 and "Ya existe" in r.json()["detail"]


def test_plan_por_cuenta_y_llave(client):
    registrar(client)
    assert client.post("/api/cuenta/llave").status_code == 402  # gratis no tiene API
    main.accounts.set_plan("ana@despacho.mx", "pro", 30)
    d = client.get("/api/plan").json()
    assert d["plan"] == "pro" and d["zip"] is True and d["anuncios"] is False

    r = client.post("/api/convertir", files=files_payload(XMLS))
    assert r.json()["hojas"] == ["facturas", "conceptos", "resumen"]

    key = client.post("/api/cuenta/llave").json()["llave"]
    client.cookies.clear()
    d = client.get("/api/plan", headers={"X-API-Key": key}).json()
    assert d["plan"] == "pro" and d["usados_hoy"] == 3  # misma cuota que la web


def test_plan_vencido(client):
    registrar(client)
    main.accounts.set_plan("ana@despacho.mx", "pro", 30)
    main.accounts._q("UPDATE users SET plan_hasta='2000-01-01'")
    assert client.get("/api/plan").json()["plan"] == "gratis"


def test_cambiar_password(client):
    registrar(client)
    assert client.post("/api/cuenta/password", json={"actual": "mala", "nueva": "otra12345"}).status_code == 400
    assert client.post("/api/cuenta/password", json={"actual": "secreta123", "nueva": "otra12345"}).status_code == 200
    assert client.get("/api/cuenta").status_code == 200  # la sesión actual sigue viva
    client.cookies.clear()
    assert client.post("/api/cuenta/entrar", json={"email": "ana@despacho.mx", "password": "otra12345"}).status_code == 200


def test_login_frena_fuerza_bruta(client):
    registrar(client)
    client.cookies.clear()
    for _ in range(main.MAX_INTENTOS):
        client.post("/api/cuenta/entrar", json={"email": "ana@despacho.mx", "password": "mala"})
    r = client.post("/api/cuenta/entrar", json={"email": "ana@despacho.mx", "password": "secreta123"})
    assert r.status_code == 429


def test_origen_ajeno_bloqueado(client):
    r = client.post("/api/cuenta/registro", headers={"Origin": "https://malo.example"},
                    json={"email": "x@y.mx", "password": "secreta123"})
    assert r.status_code == 403


def test_paginas_privadas_fuera_del_sitemap(client):
    sm = client.get("/sitemap.xml").text
    assert "/cuenta" not in sm and "/entrar" not in sm
    assert 'content="noindex' in client.get("/cuenta").text
