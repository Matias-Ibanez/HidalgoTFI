# Farmacia Hidalgo — TFI

Internal CRUD web app for a pharmacy, built with Flask + Supabase. Minimalist
Bootstrap 5 UI, lightweight session-based identity, no build step. Designed
to be extended later with real auth, RLS, and an n8n automation layer for
stock alerts.

## Setup

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows
# source .venv/bin/activate       # macOS / Linux
pip install -r requirements.txt
copy .env.example .env            # Windows
# cp .env.example .env            # macOS / Linux
```

Edit `.env` and fill in:

- `SUPABASE_URL` — your project URL, e.g. `https://xxx.supabase.co`
- `SUPABASE_KEY` — the **service_role** key (server-side only, never expose)
- `FLASK_SECRET_KEY` — any long random string
- `N8N_WEBHOOK_STOCK_URL` — optional, see [Webhook section](#webhook-n8n)

> Note: `FARMACIA_USERS` is no longer required. The login screen now asks for a
> username plus a shared password (`FarmaciaTFI`, hardcoded in
> `app/blueprints/auth.py`).

## Run

```bash
python run.py
```

Then open <http://localhost:5000>. The first page is `/login` — enter any
username and the shared password `FarmaciaTFI` to start a session.

## Docker

Prerequisites: [Docker](https://docs.docker.com/get-docker/) and Docker Compose
(v2, ships with Docker Desktop).

```bash
copy .env.example .env            # Windows
# cp .env.example .env            # macOS / Linux

# Edit .env and fill in SUPABASE_URL, SUPABASE_KEY, FLASK_SECRET_KEY, etc.

docker compose up -d --build
```

Then open <http://localhost:5000>.

The container runs gunicorn (2 workers × 2 threads) instead of Flask's dev
server. Logs stream to stdout — follow them with:

```bash
docker compose logs -f web
```

Stop the service:

```bash
docker compose down
```

After changing app code, rebuild and restart:

```bash
docker compose up -d --build
```

The `SUPABASE_KEY` (service_role) lives in `.env` on the host and is passed
to the container at runtime via `env_file`. It is never baked into the image,
so the image itself is safe to share.

## Modules

| Path | Blueprint | Description |
|------|-----------|-------------|
| `/login` | `auth` | Username + password. Password is the hardcoded `FarmaciaTFI` shared secret. |
| `/` | `dashboard` | KPI cards + 4 charts (7-day sales, top products, stock status, categories). |
| `/proveedores` | `proveedores` | Suppliers CRUD with email/phone/drogueria and activo flag. |
| `/productos` | `productos` | Products CRUD with stock badge (OK / BAJO / CRÍTICO / SIN STOCK) and n8n alert on stock transitions. |
| `/ventas` | `ventas` | Sales CRUD. On POST, decrements product stock and updates `fecha_ultima_venta`. Login required to mutate. |
| `/ventas/mias` | `ventas` | Sales attributed to the active operator. |
| `/reportes/vendedores` | `reportes` | Ranking of sellers by total facturado (window of 7/30/90 days). |
| `/recetas` | `recetas` | Prescriptions CRUD. `medicamento_nombre` is a snapshot and always required. |
| `/obras-sociales` | `obras_sociales` | Health-insurance providers CRUD; shows `codigo` and `porcentaje_cobro` prominently. |
| `/clientes-alerta` | `clientes_alerta` | Customers waiting for out-of-stock medication. Defaults to `pendiente`; toggle `?all=1` to see all. |
| `/ordenes-compra` | `ordenes_compra` | Purchase orders CRUD with `Marcar recibida` and `Cancelar` actions on detail. |
| `/webhook/*` | `webhooks` | Inbound endpoint `POST /webhook/registrar-alerta` for n8n to register waiting customers. |

Each module exposes the standard CRUD routes:

```
GET    /<resource>             list + search + pagination (50/page)
GET    /<resource>/nuevo       create form
POST   /<resource>/nuevo       create
GET    /<resource>/<id>        detail
GET    /<resource>/<id>/editar edit form
POST   /<resource>/<id>/editar update
POST   /<resource>/<id>/eliminar delete
```

`ordenes_compra` adds:

```
POST   /ordenes-compra/<id>/recibir   set estado=recibida, fecha_recepcion=now, plus optional remito + monto_real
POST   /ordenes-compra/<id>/cancelar  set estado=cancelada
```

## Dashboard

Pulls live data from Supabase and renders four Chart.js canvases. Aggregations
are done in Python:

- **Ventas últimos 7 días** (line): daily sum of `cantidad * precio_unitario`.
- **Top 10 productos** (horizontal bar): sum of `cantidad` grouped by
  `producto_id` over the last 30 days, joined to `productos.nombre`.
- **Stock por categoría** (doughnut): count of active products per `categoria`.
- **Estado de stock** (doughnut): counts of OK / BAJO / CRÍTICO / SIN STOCK.

KPIs at the top: ventas hoy (count + total), ticket promedio hoy,
stock crítico (≤ `stock_minimo`), clientes en espera (`estado = 'pendiente'`).

## Webhook (n8n)

The app fires an outbound webhook when a product's stock transitions across
the `stock_minimo` (→ BAJO) or `punto_reorden` (→ CRÍTICO) thresholds. The
webhook fires once per transition, comparing the previous and new stock values
on update (see `app/blueprints/productos.py`).

Set `N8N_WEBHOOK_STOCK_URL` in `.env` to your n8n webhook URL. If unset,
the helper logs at DEBUG and skips silently.

Payload sent:

```json
{
  "producto_id": 123,
  "nombre": "Ibuprofeno 400mg",
  "codigo_barras": "7790000000000",
  "stock_actual": 3,
  "stock_minimo": 10,
  "punto_reorden": 5,
  "status": "BAJO",
  "laboratorio": "Bayer",
  "proveedor_id": 4
}
```

### Inbound: `POST /webhook/registrar-alerta`

n8n can call back into the app to register a waiting customer:

```bash
curl -X POST http://localhost:5000/webhook/registrar-alerta \
  -H "Content-Type: application/json" \
  -d '{"telefono":"+5491155554444","medicamento_nombre":"Ibuprofeno","nombre_paciente":"Juan Pérez"}'
```

Returns `201 {"ok": true, "id": <new_id>}` or `400` if `telefono` /
`medicamento_nombre` are missing.

## Known limits

- **Lightweight identity, not real auth.** Login accepts any username plus
  the hardcoded shared password `FarmaciaTFI` (see
  `app/blueprints/auth.py`). Fine for an internal MVP; replace with
  Flask-Login + bcrypt + per-user accounts before exposing to the internet.
- **No RLS policies assumed.** The app uses the `service_role` key, which
  bypasses RLS. Use the anon key + RLS once auth is added.
- **Aggregations are done in Python.** The dashboard and ranking fetch rows
  and sum in Python. For very large datasets, define Postgres views or RPC
  functions and call them with `.rpc()`. Current approach works comfortably
  up to a few thousand ventas in the relevant window.
- **Ventas stock update is non-atomic.** Insert venta → update stock is two
  separate calls. For low-traffic internal use this is fine; for higher
  throughput wrap both in a Postgres RPC or a Supabase Edge Function.
- **No CSRF protection.** Will need Flask-WTF or a token middleware once
  auth is in place.

## Next steps

- Replace the hardcoded shared password with Flask-Login + bcrypt-hashed per-user passwords.
- Switch to the anon key with RLS policies per role (admin, farmacéutico).
- Move dashboard aggregations to Postgres views called via `.rpc()`.
- Replace manual stock decrement on ventas with an RPC that does both writes
  in a single transaction.
- Wire `audit_log` writes via Postgres triggers.

## Project layout

```
HidalgoTFI/
├── run.py                    entry point
├── config.py                 env loader
├── db.py                     Supabase client (lazy singleton)
├── webhooks.py               n8n helper
├── app/
│   ├── __init__.py           create_app(), blueprint registration
│   ├── auth.py               lightweight session identity helpers
│   ├── errors.py             safe_single / fetch_or_404 / error handlers
│   ├── utils.py              formatters and helpers
│   └── blueprints/
│       ├── auth.py           /login, /logout
│       ├── dashboard.py
│       ├── proveedores.py
│       ├── productos.py
│       ├── ventas.py
│       ├── recetas.py
│       ├── obras_sociales.py
│       ├── clientes_alerta.py
│       ├── ordenes_compra.py
│       ├── reportes.py
│       └── webhooks.py
├── templates/
│   ├── base.html
│   ├── dashboard.html
│   ├── auth/                 login screen
│   ├── reportes/             vendedores ranking
│   ├── _components/
│   └── <module>/
├── tests/                    pytest suite (utils, stock, auth, ventas)
└── static/css/app.css
```