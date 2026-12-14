"""API y sitio del convertidor CFDI XML -> Excel con planes Gratis / Pro / Despacho."""
import base64
import hashlib
import html
import io
import json
import os
import zipfile
from datetime import date
from pathlib import Path

import time
from dataclasses import dataclass

from fastapi import Body, Cookie, FastAPI, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from cfdi_parser import CFDIError, parse_cfdi
from excel_export import build_workbook, summarize
from accounts import AccountError, AccountStore, effective_plan
from usage_store import UsageStore

BASE = Path(__file__).parent

# ---------------------------------------------------------------- configuración
SITE_NAME = os.getenv("SITE_NAME", "FacturasAExcel")
SITE_URL = os.getenv("SITE_URL", "http://localhost:8000").rstrip("/")
CONTACT_EMAIL = os.getenv("CONTACT_EMAIL", "contacto@example.com")
LEGAL_NAME = os.getenv("LEGAL_NAME", "")                  # tu nombre o razón social (aviso de privacidad)
WHATSAPP = os.getenv("WHATSAPP", "")                      # ej. 5215512345678
ADSENSE_CLIENT = os.getenv("ADSENSE_CLIENT", "")          # ej. ca-pub-1234567890123456
ADSENSE_SLOT_TOP = os.getenv("ADSENSE_SLOT_TOP", "")
ADSENSE_SLOT_BOTTOM = os.getenv("ADSENSE_SLOT_BOTTOM", "")
PAY_PRO_URL = os.getenv("PAY_PRO_URL", "/contacto?plan=pro")
PAY_DESPACHO_URL = os.getenv("PAY_DESPACHO_URL", "/contacto?plan=despacho")
IP_SALT = os.getenv("IP_SALT", "cambia-esta-sal")
DB_PATH = os.getenv("DB_PATH", str(BASE / "data" / "usage.db"))

PLANS = {
    "gratis":   {"diario": 10,   "por_envio": 10,   "zip": False, "hojas": ["facturas"], "marca": True,  "precio": 0},
    "pro":      {"diario": 500,  "por_envio": 200,  "zip": True,  "hojas": ["facturas", "conceptos", "resumen"], "marca": False, "precio": 99},
    "despacho": {"diario": 5000, "por_envio": 1000, "zip": True,  "hojas": ["facturas", "conceptos", "resumen"], "marca": False, "precio": 299},
}

# Llaves por variable de entorno (separadas por coma). Siguiente paso: tabla en
# PostgreSQL que se llene sola con el webhook de Stripe / Mercado Pago.
API_KEYS = {k.strip(): "pro" for k in os.getenv("PRO_KEYS", "").split(",") if k.strip()}
API_KEYS |= {k.strip(): "despacho" for k in os.getenv("DESPACHO_KEYS", "").split(",") if k.strip()}

MAX_XML = 2 * 1024 * 1024          # 2 MB por XML
MAX_ZIP = 50 * 1024 * 1024         # 50 MB por ZIP
MAX_ZIP_ENTRIES = 5000

SESSION_COOKIE = "fx_sesion"
COOKIE_SECURE = SITE_URL.startswith("https://")

usage = UsageStore(DB_PATH)
accounts = AccountStore(DB_PATH)
app = FastAPI(title=f"{SITE_NAME} API", docs_url="/api/docs", redoc_url=None)
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    resp.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if request.url.path.startswith("/static/"):
        resp.headers.setdefault("Cache-Control", "public, max-age=86400")
    return resp


# ---------------------------------------------------------------- planes / identidad
@dataclass
class Ctx:
    plan: str
    cfg: dict
    ident: str
    user: object = None      # fila de la tabla users o None
    llave_valida: bool = True


def _ip_hash(request: Request) -> str:
    ip = request.client.host if request.client else "0.0.0.0"
    # Guardamos un hash, no la IP (ver aviso de privacidad).
    return hashlib.sha256(f"{IP_SALT}:{ip}".encode()).hexdigest()[:24]


def contexto(request: Request, api_key: str | None) -> Ctx:
    """Quién hace la petición y con qué plan: sesión (cookie) > llave de API > gratis por IP."""
    key = (api_key or "").strip()
    user = accounts.by_session(request.cookies.get(SESSION_COOKIE))
    if user is None and key:
        user = accounts.by_api_key(key)
    if user is not None:
        plan = effective_plan(user)
        # Gratis se sigue contando por IP: crear cuentas no regala más XML.
        ident = f"user:{user['id']}" if plan != "gratis" else "ip:" + _ip_hash(request)
        return Ctx(plan, PLANS[plan], ident, user)
    if key in API_KEYS:  # llaves de cliente definidas por variable de entorno
        plan = API_KEYS[key]
        return Ctx(plan, PLANS[plan], "key:" + hashlib.sha256(key.encode()).hexdigest()[:24])
    return Ctx("gratis", PLANS["gratis"], "ip:" + _ip_hash(request), llave_valida=not key)


# ---------------------------------------------------------------- páginas HTML
LAYOUT = (BASE / "templates" / "layout.html").read_text(encoding="utf-8")

PAGES = {
    "/": ("index.html", "Convertir XML CFDI a Excel gratis | Facturas del SAT a Excel",
          "Convierte tus facturas XML del SAT (CFDI 3.3 y 4.0) a Excel en segundos. Gratis, sin registro y sin guardar tus archivos. UUID, RFC, IVA, ISR retenido y conceptos."),
    "/privacidad": ("privacidad.html", "Aviso de privacidad", "Cómo tratamos tus datos y archivos."),
    "/terminos": ("terminos.html", "Términos y condiciones", "Condiciones de uso del servicio."),
    "/contacto": ("contacto.html", "Contacto", "Escríbenos para soporte, planes o facturación."),
    "/acerca": ("acerca.html", "Acerca de", "Quiénes somos y por qué hicimos esta herramienta."),
    "/entrar": ("entrar.html", "Iniciar sesión", "Entra a tu cuenta para usar tu plan Pro o Despacho."),
    "/registro": ("registro.html", "Crear cuenta", "Crea tu cuenta gratis y contrata Pro o Despacho cuando lo necesites."),
    "/cuenta": ("cuenta.html", "Mi cuenta", "Tu plan, uso del día y llave de API."),
    "/guias": ("guias.html", "Guías de facturación electrónica", "Guías prácticas sobre CFDI, XML del SAT y Excel."),
    "/guias/descargar-xml-sat": ("guia-descargar-xml.html", "Cómo descargar tus facturas XML del SAT",
                                 "Paso a paso para bajar tus CFDI emitidos y recibidos desde el portal del SAT."),
    "/guias/que-es-el-uuid": ("guia-uuid.html", "¿Qué es el UUID o folio fiscal de una factura?",
                              "Para qué sirve el UUID del CFDI, dónde encontrarlo y cómo verificarlo."),
    "/guias/xml-a-excel-para-tu-contabilidad": ("guia-contabilidad.html", "Cómo usar el Excel de tus XML en tu contabilidad",
                                                "Ideas para conciliar, revisar IVA y preparar tu declaración con el Excel de tus facturas."),
}


# Páginas que no deben aparecer en Google.
PRIVATE = {"/entrar", "/registro", "/cuenta"}


def _ads_head() -> str:
    if not ADSENSE_CLIENT:
        return ""
    c = html.escape(ADSENSE_CLIENT)
    return (f'<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client={c}" '
            f'crossorigin="anonymous"></script>')


def _ad_slot(slot: str) -> str:
    if not (ADSENSE_CLIENT and slot):
        return ""
    return (f'<div class="ad publicidad" hidden><ins class="adsbygoogle" style="display:block" '
            f'data-ad-client="{html.escape(ADSENSE_CLIENT)}" data-ad-slot="{html.escape(slot)}" '
            f'data-ad-format="auto" data-full-width-responsive="true"></ins></div>')


def _render(path: str) -> str:
    file, title, desc = PAGES[path]
    body = (BASE / "templates" / "pages" / file).read_text(encoding="utf-8")
    config = {
        "plans": {k: {kk: v[kk] for kk in ("diario", "por_envio", "zip", "precio")} for k, v in PLANS.items()},
        "payPro": PAY_PRO_URL, "payDespacho": PAY_DESPACHO_URL, "ads": bool(ADSENSE_CLIENT),
    }
    wa = f"https://wa.me/{WHATSAPP}" if WHATSAPP else ""
    tokens = {
        "{{CONTENT}}": body,  # primero: el contenido también usa tokens
        "{{TITLE}}": html.escape(title if path == "/" else f"{title} | {SITE_NAME}"),
        "{{DESCRIPTION}}": html.escape(desc),
        "{{CANONICAL}}": html.escape(SITE_URL + path),
        "{{ROBOTS}}": "noindex, nofollow" if path in PRIVATE else "index, follow",
        "{{LEGAL_NAME}}": html.escape(LEGAL_NAME or SITE_NAME),
        "{{SITE_NAME}}": html.escape(SITE_NAME),
        "{{SITE_URL}}": html.escape(SITE_URL),
        "{{CONTACT_EMAIL}}": html.escape(CONTACT_EMAIL),
        "{{WHATSAPP_URL}}": html.escape(wa or f"mailto:{CONTACT_EMAIL}"),
        "{{WHATSAPP_LABEL}}": "WhatsApp" if wa else "correo",
        "{{ADS_HEAD}}": _ads_head(),
        "{{AD_TOP}}": _ad_slot(ADSENSE_SLOT_TOP),
        "{{AD_BOTTOM}}": _ad_slot(ADSENSE_SLOT_BOTTOM),
        "{{PAY_PRO}}": html.escape(PAY_PRO_URL),
        "{{PAY_DESPACHO}}": html.escape(PAY_DESPACHO_URL),
        "{{CONFIG_JSON}}": json.dumps(config).replace("</", "<\\/"),
        "{{YEAR}}": str(date.today().year),
        "{{UPDATED}}": "14 de diciembre de 2026",
    }
    for plan, cfg in PLANS.items():
        tokens[f"{{{{{plan.upper()}_DIARIO}}}}"] = f"{cfg['diario']:,}"
        tokens[f"{{{{{plan.upper()}_PRECIO}}}}"] = str(cfg["precio"])
    out = LAYOUT
    for k, v in tokens.items():
        out = out.replace(k, v)
    return out


RENDERED = {p: _render(p) for p in PAGES}


def _page_route(path: str):
    async def handler():
        return HTMLResponse(RENDERED[path])
    return handler


for _p in PAGES:
    app.add_api_route(_p, _page_route(_p), methods=["GET"], include_in_schema=False)


@app.get("/robots.txt", include_in_schema=False)
def robots():
    return PlainTextResponse(f"User-agent: *\nAllow: /\nDisallow: /api/\nSitemap: {SITE_URL}/sitemap.xml\n")


@app.get("/sitemap.xml", include_in_schema=False)
def sitemap():
    urls = "".join(f"<url><loc>{html.escape(SITE_URL + p)}</loc></url>" for p in PAGES if p not in PRIVATE)
    xml = f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>'
    return Response(xml, media_type="application/xml")


@app.get("/ads.txt", include_in_schema=False)
def ads_txt():
    if not ADSENSE_CLIENT:
        raise HTTPException(404)
    pub = ADSENSE_CLIENT.replace("ca-", "")
    return PlainTextResponse(f"google.com, {pub}, DIRECT, f08c47fec0942fa0\n")


@app.get("/healthz", include_in_schema=False)
def healthz():
    return {"ok": True}


@app.exception_handler(404)
async def not_found(request: Request, exc):
    if request.url.path.startswith("/api/"):
        return JSONResponse({"detail": getattr(exc, "detail", "No encontrado")}, status_code=404)
    return HTMLResponse(RENDERED["/"].replace("<main", '<div class="banner-404">Esa página no existe. Te dejamos el convertidor 👇</div><main', 1),
                        status_code=404)


# ---------------------------------------------------------------- API: plan
@app.get("/api/plan")
def get_plan(request: Request, x_api_key: str | None = Header(default=None)):
    c = contexto(request, x_api_key)
    u = accounts.public(c.user)
    return {"plan": c.plan, "llave_valida": c.llave_valida, "usados_hoy": usage.used(c.ident),
            "limite_diario": c.cfg["diario"], "por_envio": c.cfg["por_envio"], "zip": c.cfg["zip"],
            "anuncios": c.plan == "gratis",
            "usuario": {"email": u["email"], "nombre": u["nombre"]} if u else None}


# ---------------------------------------------------------------- API: cuentas
_intentos: dict[str, list[float]] = {}   # intentos fallidos de login por IP (en memoria)
MAX_INTENTOS, VENTANA = 8, 15 * 60


def _mismo_origen(request: Request):
    """Defensa CSRF extra (además de SameSite=Lax): el Origin, si viene, debe ser este sitio."""
    origin = request.headers.get("origin")
    if origin and origin.rstrip("/") not in (SITE_URL, f"{request.url.scheme}://{request.url.netloc}"):
        raise HTTPException(403, "Origen no permitido.")


def _frenar(request: Request):
    ahora, k = time.time(), _ip_hash(request)
    recientes = [t for t in _intentos.get(k, []) if ahora - t < VENTANA]
    _intentos[k] = recientes
    if len(recientes) >= MAX_INTENTOS:
        raise HTTPException(429, "Demasiados intentos. Espera unos minutos e intenta de nuevo.")


def _fallo(request: Request):
    _intentos.setdefault(_ip_hash(request), []).append(time.time())


def _con_sesion(user_id: int, body: dict) -> JSONResponse:
    resp = JSONResponse(body)
    resp.set_cookie(SESSION_COOKIE, accounts.new_session(user_id), max_age=30 * 86400, httponly=True,
                    secure=COOKIE_SECURE, samesite="lax", path="/")
    return resp


def _usuario(request: Request):
    user = accounts.by_session(request.cookies.get(SESSION_COOKIE))
    if user is None:
        raise HTTPException(401, "Inicia sesión para continuar.")
    return user


@app.post("/api/cuenta/registro", tags=["cuenta"])
def registro(request: Request, email: str = Body(...), password: str = Body(...), nombre: str = Body("")):
    _mismo_origen(request)
    _frenar(request)
    try:
        user = accounts.create_user(email, password, nombre)
    except AccountError as e:
        _fallo(request)
        raise HTTPException(400, str(e))
    return _con_sesion(user["id"], {"ok": True, "usuario": accounts.public(user)})


@app.post("/api/cuenta/entrar", tags=["cuenta"])
def entrar(request: Request, email: str = Body(...), password: str = Body(...)):
    _mismo_origen(request)
    _frenar(request)
    user = accounts.authenticate(email, password)
    if user is None:
        _fallo(request)
        raise HTTPException(401, "Correo o contraseña incorrectos.")
    return _con_sesion(user["id"], {"ok": True, "usuario": accounts.public(user)})


@app.post("/api/cuenta/salir", tags=["cuenta"])
def salir(request: Request, fx_sesion: str | None = Cookie(default=None)):
    _mismo_origen(request)
    accounts.end_session(fx_sesion)
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(SESSION_COOKIE, path="/")
    return resp


@app.get("/api/cuenta", tags=["cuenta"])
def mi_cuenta(request: Request):
    user = _usuario(request)
    c = contexto(request, None)
    return {**accounts.public(user), "usados_hoy": usage.used(c.ident), "limite_diario": c.cfg["diario"],
            "por_envio": c.cfg["por_envio"], "zip": c.cfg["zip"], "api": c.plan == "despacho"}


@app.post("/api/cuenta/llave", tags=["cuenta"])
def nueva_llave(request: Request):
    """Genera (o reemplaza) la llave de API. Se muestra una sola vez."""
    _mismo_origen(request)
    user = _usuario(request)
    if effective_plan(user) == "gratis":
        raise HTTPException(402, "La llave de API es para planes Pro y Despacho.")
    key = accounts.new_api_key(user["id"])
    return {"llave": key, "llave_hint": accounts.public(accounts.get(user["id"]))["llave_hint"]}


@app.post("/api/cuenta/password", tags=["cuenta"])
def cambiar_password(request: Request, actual: str = Body(...), nueva: str = Body(...)):
    _mismo_origen(request)
    user = _usuario(request)
    if accounts.authenticate(user["email"], actual) is None:
        raise HTTPException(400, "Tu contraseña actual no coincide.")
    try:
        accounts.set_password(user["id"], nueva)
    except AccountError as e:
        raise HTTPException(400, str(e))
    return _con_sesion(user["id"], {"ok": True})  # las demás sesiones se cierran


# ---------------------------------------------------------------- API: convertir


def _extraer_xmls(archivos: list[tuple[str, bytes]], permite_zip: bool) -> tuple[list[tuple[str, bytes]], list[str]]:
    xmls, avisos = [], []
    for name, data in archivos:
        low = name.lower()
        if low.endswith(".zip"):
            if not permite_zip:
                raise HTTPException(402, "Subir ZIP es función Pro. Descomprímelo y sube los XML, o pásate a Pro.")
            if len(data) > MAX_ZIP:
                raise HTTPException(413, f"{name} pesa más de 50 MB.")
            try:
                with zipfile.ZipFile(io.BytesIO(data)) as z:
                    infos = [i for i in z.infolist()
                             if not i.is_dir() and i.filename.lower().endswith(".xml")
                             and not i.filename.startswith("__MACOSX/")]
                    if len(infos) > MAX_ZIP_ENTRIES:
                        raise HTTPException(413, f"{name} tiene más de {MAX_ZIP_ENTRIES} XML.")
                    for info in infos:
                        if info.file_size > MAX_XML:
                            avisos.append(f"{Path(info.filename).name}: pesa más de 2 MB, se omitió")
                            continue
                        xmls.append((Path(info.filename).name, z.read(info)))
            except (zipfile.BadZipFile, RuntimeError, NotImplementedError):
                raise HTTPException(400, f"{name} no es un ZIP válido o está protegido con contraseña.")
        elif low.endswith(".xml"):
            if len(data) > MAX_XML:
                raise HTTPException(413, f"{name} pesa más de 2 MB.")
            xmls.append((name, data))
        else:
            avisos.append(f"{name}: no es XML ni ZIP, se omitió")
    return xmls, avisos


@app.post("/api/convertir")
async def convertir(request: Request, archivos: list[UploadFile] = File(...),
                    formato: str = Query("json", pattern="^(json|xlsx)$"),
                    x_api_key: str | None = Header(default=None)):
    """Convierte XML (o ZIP con XML) a Excel.

    - `formato=json` (por defecto): regresa el resumen y el Excel en base64 (lo usa la web).
    - `formato=xlsx`: regresa directamente el archivo .xlsx (útil para integraciones).
    """
    c = contexto(request, x_api_key)
    plan, cfg, ident = c.plan, c.cfg, c.ident

    leidos = []
    for f in archivos:
        if f.size is not None and f.size > MAX_ZIP:
            raise HTTPException(413, f"{f.filename} es demasiado grande.")
        leidos.append((f.filename or "archivo", await f.read()))

    # 1. Extraer XML (sueltos o dentro de ZIP)
    xmls, errores = _extraer_xmls(leidos, cfg["zip"])
    if not xmls:
        raise HTTPException(400, "No se encontraron archivos XML.")

    # 2. Límite por envío
    if len(xmls) > cfg["por_envio"]:
        extra = " Pásate a Pro para más." if plan == "gratis" else ""
        raise HTTPException(402, f"Tu plan permite {cfg['por_envio']} XML por envío y mandaste {len(xmls)}.{extra}")

    # 3. Parsear
    facturas, vistos = [], set()
    for name, data in xmls:
        try:
            f = parse_cfdi(data, name)
        except CFDIError as e:
            errores.append(str(e))
            continue
        if f["UUID"] and f["UUID"] in vistos:
            errores.append(f"{name}: duplicado (UUID {f['UUID']})")
            continue
        vistos.add(f["UUID"])
        facturas.append(f)

    if not facturas:
        return JSONResponse({"detail": "Ningún XML válido.", "errores": errores[:50]}, status_code=422)

    # 4. Límite diario (atómico; solo cuenta las facturas válidas)
    ok, usados = usage.reserve(ident, len(facturas), cfg["diario"])
    if not ok:
        restantes = max(cfg["diario"] - usados, 0)
        extra = " Pásate a Pro para más." if plan == "gratis" else ""
        raise HTTPException(429, f"Límite diario alcanzado: te quedan {restantes} de {cfg['diario']} hoy.{extra}")

    facturas.sort(key=lambda f: str(f["Fecha"] or ""))
    excel = build_workbook(facturas, cfg["hojas"], cfg["marca"], SITE_NAME, SITE_URL)
    nombre = f"facturas_cfdi_{date.today().isoformat()}.xlsx"

    if formato == "xlsx":
        return StreamingResponse(
            io.BytesIO(excel),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{nombre}"',
                     "X-Procesados": str(len(facturas)), "X-Errores": str(len(errores))},
        )

    return {
        "plan": plan,
        "usados_hoy": usados,
        "limite_diario": cfg["diario"],
        "resumen": summarize(facturas),
        "errores": errores[:50],
        "total_errores": len(errores),
        "hojas": cfg["hojas"],
        "nombre": nombre,
        "excel_b64": base64.b64encode(excel).decode(),
    }
