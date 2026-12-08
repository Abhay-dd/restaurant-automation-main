# Going online: Render (backend) + Vercel (frontend) + Supabase (database)

```
browser ──https──▶ Vercel (React app, frontend/)
                     └─ /api/* rewritten ──▶ Render (FastAPI, backend/) ──SSL──▶ Supabase Postgres (Session pooler)
```

The browser only ever talks to your Vercel address: Vercel forwards `/api/*` to Render. So the session cookie is
first-party, `COOKIE_SAMESITE=lax` keeps working, and CORS hardly comes into play.

Do the steps in this order: **1. Render → 2. Vercel → 3. connect the two → 4. QR codes**.

---

## 1. Backend on Render (free web service, Singapore)

1. <https://dashboard.render.com> → **New → Web Service** → connect your GitHub repo.
2. Settings:

   | Field | Value |
   |---|---|
   | Branch | `develop` (or `main` once you merge) |
   | Region | **Singapore** |
   | Root Directory | `backend` |
   | Runtime / Language | Python 3 |
   | Build Command | `pip install uv && uv sync --frozen --no-dev` |
   | Start Command | `uv run --frozen --no-dev alembic upgrade head && uv run --frozen --no-dev python -m app` |
   | Instance Type | Free |
   | Health Check Path | `/docs` (optional) |

   The start command runs pending migrations on every start, then the server. `--frozen --no-dev` stops
   `uv run` from re-syncing and installing the test tools (pytest, ruff) at every start. The shorter
   `uv run alembic upgrade head && uv run python -m app` also works, but each start (including every wake-up
   on the free plan) then spends time installing those tools. uv reads
   `backend/.python-version` and installs Python 3.12 itself.

3. **Environment** (Render → your service → Environment → Add). Values in `<…>` are yours. Generate secrets
   on your Mac and paste them; never commit them.

   | Key | Value | Notes |
   |---|---|---|
   | `DB_HOST` | `aws-0-ap-northeast-1.pooler.supabase.com` | Supabase **Session pooler** host (Connect → Session pooler) |
   | `DB_PORT` | `5432` | Session pooler. Not 6543 (transaction pooler) |
   | `DB_USER` | `postgres.<project-ref>` | |
   | `DB_PASSWORD` | `<your Supabase DB password>` | letters and numbers only is safest |
   | `DB_NAME` | `postgres` | |
   | `DB_SSL` | `require` | |
   | `DB_STARTUP_TIMEOUT` | `15` | |
   | `JWT_SECRET` | `<openssl rand -hex 32>` | **required**: the server refuses to start with the dev default while `COOKIE_SECURE=true` |
   | `DATA_ENCRYPTION_KEY` | `<openssl rand -base64 32>` | encrypts the stored WhatsApp API key. Set it once and **never change it** (a new key makes saved WhatsApp keys unreadable; managers would re-enter them) |
   | `COOKIE_SECURE` | `true` | https only |
   | `COOKIE_SAMESITE` | `lax` | |
   | `FORWARDED_ALLOW_IPS` | `*` | trust Render's proxy for the client IP and https scheme |
   | `CORS_ORIGINS` | `["https://<your-app>.vercel.app"]` | JSON list; fill in after step 2 |
   | `PUBLIC_APP_URL` | `https://<your-app>.vercel.app` | table QR codes point here; fill in after step 2 |
   | `PUBLIC_API_URL` | `https://<your-backend>.onrender.com` | WhatsApp fetches bill PDFs and sends webhooks here |
   | `HOST` | `0.0.0.0` | listen on all interfaces (the app also does this by itself on Render) |
   | `RELOAD` | `false` | no auto-restart in production |
   | `PYTHON_VERSION` | `3.12.8` | Render's Python, used to install uv. The app itself runs on the 3.12 that uv installs from `backend/.python-version` |
   | `JOBS_ENABLED` | `true` | background jobs (WhatsApp key re-checks, data hygiene) |
   | `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_APP_SECRET` | `<from Meta>` | only if you use WhatsApp webhooks |
   | `WHATSAPP_BILL_TEMPLATE`, `WHATSAPP_CAMPAIGN_TEMPLATE`, `WHATSAPP_DIRECTIVE_TEMPLATE`, `WHATSAPP_REVIEW_TEMPLATE`, `WHATSAPP_LOYALTY_TEMPLATE`, `WHATSAPP_TEMPLATE_LANG` | `<approved template names>`, `en` | optional |

   **Do not set** `PORT`: Render provides it and the server uses it.

   To make secrets on your Mac:
   ```bash
   openssl rand -hex 32        # JWT_SECRET
   openssl rand -base64 32     # DATA_ENCRYPTION_KEY
   ```

4. **Create Web Service**. The log should end with `Database reachable at …pooler.supabase.com…` and
   `Uvicorn running on http://0.0.0.0:<port>`. Open `https://<your-backend>.onrender.com/docs` to check.
   - `password authentication failed`: `DB_PASSWORD` is wrong.
   - `Tenant or user not found`: `DB_USER` is missing the `.<project-ref>` part.
   - `JWT_SECRET is still the development default`: set `JWT_SECRET`.

## Free plan limits

- **Render free** sleeps after **15 minutes** without traffic. The next request waits up to about a minute
  while it wakes (the app may show a loading error once; refresh). Background jobs only run while it is awake.
  Use a paid instance for a restaurant in daily service.
- **Supabase free** has **no automatic backups**, and a project with no activity for a week can be paused.
  Make your own backup regularly from your Mac (needs `pg_dump` the same major version as Supabase's
  Postgres or newer; keep the file private, it holds staff and customer data):
  ```bash
  pg_dump -Fc "postgresql://postgres.<project-ref>@aws-0-ap-northeast-1.pooler.supabase.com:5432/postgres?sslmode=require" \
    -f restaurant-$(date +%F).dump        # asks for the DB password
  ```

---

## 2. Frontend on Vercel

1. **Point the rewrite at your backend.** Edit `frontend/vercel.json` and replace
   `https://YOUR-BACKEND.onrender.com` with your Render URL (keep `/api/:path*` at the end):
   ```json
   { "source": "/api/:path*", "destination": "https://restaurant-api-xyz.onrender.com/api/:path*" }
   ```
   Commit and push. Whenever the Render URL changes, change this line, commit and push again (Vercel redeploys).
2. <https://vercel.com/new> → import the GitHub repo.
3. Settings:

   | Field | Value |
   |---|---|
   | Root Directory | `frontend` |
   | Framework Preset | Vite (also set in `vercel.json`) |
   | Build Command | `npm run build` |
   | Output Directory | `dist` |
   | Production Branch | `develop` (Settings → Git), or `main` once you merge |

4. **Environment variables: none.** Leave `VITE_API_URL` **unset**: the app calls `/api/v1/…` on its own
   address, and the rewrite forwards it to Render. (Setting it to the Render URL would make the cookie
   cross-site and logins would fail.)
5. **Deploy.** Note your address, e.g. `https://<your-app>.vercel.app`.

The second rewrite (`/(.*)` → `/index.html`) lets a page refresh or a shared link such as `/r/<slug>/t/<token>`
open the React app instead of a Vercel 404. Real files (JavaScript, CSS, images) are still served directly.

---

## 3. Connect the two (after both are live)

On **Render → Environment**, set (or correct) and save; Render restarts the service:

| Key | Value |
|---|---|
| `CORS_ORIGINS` | `["https://<your-app>.vercel.app"]` (add your own domain too if you add one: `["https://<your-app>.vercel.app","https://order.example.in"]`) |
| `PUBLIC_APP_URL` | `https://<your-app>.vercel.app` (or your own domain) |
| `PUBLIC_API_URL` | `https://<your-backend>.onrender.com` |

Then check: open the Vercel address, sign in as super admin, open a page and **refresh** it. It must stay
signed in and on the same page. (The API docs are only on the backend address:
`https://<your-backend>.onrender.com/docs`.)

If you use WhatsApp webhooks: in the Meta dashboard, set the callback URL to
`https://<your-backend>.onrender.com/api/v1/webhooks/whatsapp` (also shown on the app's WhatsApp API page).

---

## 4. Table QR codes

A table's QR code points to `{PUBLIC_APP_URL}/r/<restaurant code>/t/<table token>`. Codes printed while you
ran the app locally point to your Mac's address and will not work for guests.

After `PUBLIC_APP_URL` is set: sign in as a manager → **Tables** → download each table's QR again and reprint
it. The table token stays the same, so downloading again is enough. Use **New QR** only to cancel an old code
(for example a lost or copied one): it changes the token and the old printout stops working.

Scan one printed code with a phone (on mobile data, not your Wi-Fi) and place a test order.

---

## 5. Before real guests

- Demo accounts: their passwords were replaced (see `backend/new-staff-passwords.txt`, git-ignored). Replace
  demo staff with real accounts, and remove demo restaurants you will not use.
- Supabase: keep the **Data API off** (the app does not use row-level security).
- Keep `backend/.env` (local) and the Render environment as the only places secrets live.

## Switching back to local development

Nothing above changes local development: `backend/.env` keeps `COOKIE_SECURE=false`, `HOST=127.0.0.1`,
and `npm run dev` proxies `/api` to `localhost:8000` (see the README).
