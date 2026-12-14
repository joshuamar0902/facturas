# Guía para publicar FacturasAExcel

Ruta recomendada: **GitHub → Render (Docker) → dominio propio → Search Console → pagos → AdSense**.
Tiempo aproximado: 1–2 horas (sin contar la aprobación de AdSense).

---

## 0. Antes de empezar
- [ ] Prueba en local: `pytest` en verde y `uvicorn main:app --reload --env-file .env` funcionando.
- [ ] Decide nombre y dominio (ej. `facturasaexcel.com` o `.mx`). Cómpralo en Cloudflare, Namecheap, GoDaddy o Akky (.mx).
- [ ] Ten un correo de contacto en ese dominio (Zoho Mail gratis, o Google Workspace).

## 1. Subir el código a GitHub
```powershell
cd C:\Users\USER\Desktop\cfdi-excel
git init
git add .
git commit -m "Primera versión"
```
Crea un repo **privado** en github.com (sin README) y:
```powershell
git remote add origin https://github.com/TU_USUARIO/cfdi-excel.git
git branch -M main
git push -u origin main
```
`.gitignore` ya excluye `venv/`, `.env` y `data/`. **Nunca subas `.env`** (tiene tus llaves).

## 2. Publicar en Render
1. Crea cuenta en https://render.com con tu GitHub.
2. **New + → Blueprint** → elige el repo. Render lee `render.yaml` y crea el servicio con Docker.
3. Llena las variables que pide:

| Variable | Valor |
|---|---|
| `SITE_URL` | `https://tudominio.com` (sin `/` al final) |
| `CONTACT_EMAIL` | `contacto@tudominio.com` |
| `LEGAL_NAME` | tu nombre o razón social (sale en el aviso de privacidad) |
| `PRO_KEYS` / `DESPACHO_KEYS` | llaves de clientes separadas por coma (al inicio puede ir vacío) |
| `PAY_PRO_URL` / `PAY_DESPACHO_URL` | links de pago (paso 5); vacío = manda a /contacto |
| `ADSENSE_CLIENT` | vacío hasta que te aprueben |

`IP_SALT` se genera sola.

4. Espera el deploy y abre la URL `https://facturas-a-excel.onrender.com`. Revisa `/healthz` → `{"ok":true}`.

**Plan free vs Starter ($7 USD/mes):** el free se duerme tras ~15 min sin visitas (la primera visita tarda ~1 min en despertar) y el contador de uso se reinicia en cada deploy. Para un sitio público con AdSense y clientes que pagan, usa **Starter**. Opcional: agrega un *Disk* montado en `/data` para que el contador sobreviva deploys.

> Alternativa equivalente: **Railway** (New Project → Deploy from GitHub; detecta el `Dockerfile`; agrega las mismas variables y un Volume en `/data`).

## 3. Conectar tu dominio
1. Render → tu servicio → **Settings → Custom Domains** → agrega `tudominio.com` y `www.tudominio.com`.
2. En tu proveedor de dominio crea los registros DNS que Render te muestre (un `CNAME` para `www` y un `A`/`ALIAS` para la raíz).
3. Render emite el certificado HTTPS solo (minutos a pocas horas).
4. Actualiza `SITE_URL=https://tudominio.com` y vuelve a desplegar (el sitemap y las URLs canónicas lo usan).

## 4. Google Search Console (que te encuentren)
1. https://search.google.com/search-console → agrega la propiedad de dominio y verifícala con el registro TXT.
2. **Sitemaps** → envía `https://tudominio.com/sitemap.xml`.
3. Pide indexar la portada y las 3 guías.
4. Escribe más guías (una por semana ayuda mucho): copia un archivo de `templates/pages/guia-*.html`, agrégalo en `PAGES` de `main.py` y en `guias.html`.

## 5. Cobrar (Pro / Despacho)
**Versión rápida (sin programar), recomendada para empezar:**
1. Crea una cuenta en **Stripe** (acepta empresas y personas físicas en México) o **Mercado Pago**.
2. Crea un producto de suscripción mensual de $99 y otro de $299 → genera un **Payment Link** de cada uno.
3. Pon esos links en `PAY_PRO_URL` y `PAY_DESPACHO_URL`.
4. El cliente **crea su cuenta** en `/registro` (los botones "Quiero Pro / Despacho" lo llevan ahí y luego al pago, con su correo ya puesto si usas Stripe).
5. Cuando Stripe / Mercado Pago te avise del pago, activa su plan desde la **Shell** de Render:
   ```bash
   python admin.py plan correo@cliente.com pro 30        # Pro por 30 días (se suma si renueva antes)
   python admin.py plan correo@cliente.com despacho 30
   python admin.py lista                                 # ver cuentas, plan y vencimiento
   ```
   El cliente solo recarga la página: su plan aparece en **Mi cuenta** y funciona en cualquier computadora.
6. Al vencer la fecha el plan regresa solo a Gratis. Para quitarlo antes: `python admin.py plan correo@cliente.com gratis`.
7. ¿Olvidó su contraseña? `python admin.py password correo@cliente.com NuevaClave123` y se la mandas.

> ⚠️ **Las cuentas viven en SQLite (`DB_PATH`).** En el plan *free* de Render el disco se borra en cada deploy, así que **perderías las cuentas**. Antes de cobrar: cambia a plan *Starter* y agrega un **Disk** montado en `/data` (el `Dockerfile` ya usa `DB_PATH=/data/usage.db`), o migra `accounts.py` a PostgreSQL.

Las llaves por variable de entorno (`PRO_KEYS` / `DESPACHO_KEYS`) siguen funcionando para clientes antiguos o pruebas, desde "Entrar con llave de acceso" en `/entrar`.

**Cuando tengas más de ~20 clientes:** automatiza con el webhook de Stripe: en `checkout.session.completed` / `invoice.paid` llama a `accounts.set_plan(email, "pro", 31)`; en `customer.subscription.deleted`, `set_plan(email, "gratis")`.

## 6. Google AdSense
1. Requisitos: dominio propio, HTTPS, aviso de privacidad, contacto y contenido original (ya están las páginas y 3 guías; agrega más antes de solicitar).
2. Solicita en https://adsense.google.com con tu dominio.
3. Cuando te aprueben, crea 2 bloques de anuncio "Display" y pon en Render:
   `ADSENSE_CLIENT=ca-pub-…`, `ADSENSE_SLOT_TOP=…`, `ADSENSE_SLOT_BOTTOM=…`.
   `/ads.txt` se genera solo con tu ID.
4. Los anuncios solo se muestran a usuarios del plan Gratis.

## 7. Lista final antes de anunciarlo
- [ ] `https://tudominio.com` abre con candado (HTTPS).
- [ ] “Probar con ejemplos” descarga un Excel.
- [ ] Crear cuenta en `/registro`, activarla con `python admin.py plan … pro 30` y ver el plan en `/cuenta`.
- [ ] Disco persistente en `/data` (o PostgreSQL) para no perder cuentas.
- [ ] **Quita `prueba123`/`desp456` de producción**.
- [ ] `/privacidad`, `/terminos`, `/contacto` muestran tu nombre y correo reales.
- [ ] `/sitemap.xml` y `/robots.txt` usan tu dominio.
- [ ] Vista previa en redes: WhatsApp/Facebook no aceptan SVG; exporta `static/og.svg` a PNG 1200×630 como `static/og.png` y cambia la línea `og:image` en `templates/layout.html`.

## Actualizar el sitio después
```powershell
git add .
git commit -m "Describe el cambio"
git push
```
Render despliega solo con cada `push` a `main`.

## Probar la imagen Docker en tu PC (opcional)
```powershell
docker build -t cfdi-excel .
docker run -p 8000:8000 --env-file .env cfdi-excel
```
