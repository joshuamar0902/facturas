# FacturasAExcel — CFDI XML → Excel

Convierte facturas XML del SAT (CFDI 3.3 y 4.0) a Excel. Planes Gratis / Pro / Despacho, espacios para AdSense, páginas legales y guías SEO incluidas.

## Correr en local (Windows)
```powershell
python -m venv venv
venv\Scripts\activate
pip install -r requirements-dev.txt
copy .env.example .env
uvicorn main:app --reload --env-file .env
```
Abre http://localhost:8000 · Prueba **“Probar con ejemplos”** · Para ver Pro: crea una cuenta en `/registro` y actívala con
`python admin.py plan tu@correo.com pro 30` (o en `/entrar` → *Entrar con llave de acceso* → `prueba123`).

Pruebas: `pytest`

## Qué incluye
- **Convertidor**: arrastrar y soltar, lista de archivos, barra de progreso, ejemplos de demo, detección de duplicados por UUID.
- **Resultados en pantalla**: total neto (ingresos − notas de crédito), subtotal, IVA, retenciones, principales emisores, tipos de comprobante, archivos omitidos.
- **Excel**: tabla con filtros, fechas reales, formato de moneda, columna `Total MXN` (usa el tipo de cambio de la factura), fila de totales con `SUBTOTAL` (respeta filtros).
  Pro/Despacho agregan hojas *Conceptos*, *Por RFC emisor*, *Por mes* y *Por tipo*.
- **Sitio**: diseño responsivo con modo oscuro, aviso de privacidad, términos, contacto, acerca de, 3 guías, `robots.txt`, `sitemap.xml`, `ads.txt`, datos estructurados.
- **Cuentas**: registro, inicio de sesión, *Mi cuenta* (plan, uso del día, vencimiento, llave de API, cambio de contraseña). Contraseñas con scrypt, sesiones en cookie `HttpOnly`, freno a fuerza bruta. Planes se activan con `admin.py`.
- **API**: `POST /api/convertir?formato=xlsx` con header `X-API-Key` (la llave se genera en *Mi cuenta*) (docs en `/api/docs`).
- **Seguridad**: `defusedxml` (XXE / XML bomb), límites de tamaño, ZIP validado, IPs guardadas solo como hash, headers de seguridad.
- **Uso diario** en SQLite (sobrevive reinicios). Para varios servidores: cambiar `usage_store.py` por Redis/PostgreSQL.

## Planes (se cambian en `PLANS` de `main.py`)
| | Gratis | Pro $99/mes | Despacho $299/mes |
|---|---|---|---|
| XML al día | 10 | 500 | 5,000 |
| XML por envío | 10 | 200 | 1,000 |
| Subir ZIP | ❌ | ✅ | ✅ |
| Hoja Facturas + totales | ✅ | ✅ | ✅ |
| Conceptos y resúmenes | ❌ | ✅ | ✅ |
| Anuncios / marca | ✅ | ❌ | ❌ |

## Configuración
Todo por variables de entorno: ver `.env.example`.

## Publicar
Ver **[DEPLOY.md](DEPLOY.md)**.
