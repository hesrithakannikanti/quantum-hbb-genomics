# Quantum HBB Genomics

Full-stack web application and research pipeline for classifying human ***HBB* (β-globin)** genetic variants from NCBI ClinVar as **Pathogenic** vs. **Benign** across three execution modes:

1. **Classical ML** — Logistic Regression, Random Forest, and RBF SVM (6 PCA features).
2. **Quantum Simulator (QSVC)** — exact 6-qubit `ZZFeatureMap` statevector fidelity kernel on CPU (zero credit cost).
3. **IBM Quantum Hardware (`SamplerV2`)** — budget-gated compute-uncompute overlap circuits submitted with each user's encrypted IBM Quantum credentials and tracked against a default **10.0000 RU** profile budget.

All authentication, database queries, encryption, model inference, and IBM Quantum requests run strictly through the **FastAPI backend**. The browser stores only `VITE_API_BASE_URL`—no Supabase keys, IBM tokens, or JWTs in `localStorage`.

- **[Backend Guide → `backend/README.md`](backend/README.md)** — FastAPI API, Supabase Auth/DB, encryption, ML/QSVC engine, IBM Quantum runtime, SQL migrations, and research scripts.
- **[Frontend Guide → `frontend/README.md`](frontend/README.md)** — React + TypeScript + Vite + shadcn/ui architecture, theme tokens, pages/dialogs, and scripts.

---

## Architecture

```mermaid
flowchart LR
  Browser["React + Vite + shadcn UI\n(only VITE_API_BASE_URL)"]
  API["FastAPI Backend\n(HttpOnly Cookies + Origin Check)"]
  SupaAuth["Supabase Auth\n(Email Link Verification)"]
  SupaDB["Supabase Postgres\n(RLS + service_role)"]
  ML["Qiskit + scikit-learn\n(Clean 6-Qubit QSVC & Baselines)"]
  IBM["IBM Quantum Platform\n(SamplerV2 Hardware)"]

  Browser <-->|credentials: include| API
  API <--> SupaAuth
  API <--> SupaDB
  API <--> ML
  API <-->|Fernet-decrypted user creds| IBM
```

---

## Repository Structure

```text
quantum-hbb-genomics/
├── backend/
│   ├── app/
│   │   ├── main.py                      # FastAPI app, lifespan, CORS, health route
│   │   ├── config.py                    # pydantic-settings loader (reads backend/.env)
│   │   ├── dependencies.py              # Cookie auth & shared dependencies
│   │   ├── routers/
│   │   │   ├── auth.py                  # /api/auth/* (register, login, OTP verify, me, logout)
│   │   │   └── workspace.py             # /api/* (profile, credentials, samples, classify, jobs)
│   │   ├── schemas/                     # Pydantic v2 request/response models
│   │   └── services/
│   │       ├── supabase_auth.py         # Async GoTrue REST client
│   │       ├── supabase_db.py           # Async PostgREST client (service_role)
│   │       ├── crypto.py                # Fernet encryption for IBM API key & CRN
│   │       ├── ml_engine.py             # Clean StratifiedGroupKFold trainer & QSVC kernel
│   │       └── quantum_hardware.py      # IBM Quantum verify, submit, and poll helpers
│   ├── sql/
│   │   ├── 001_schema.sql               # Complete Postgres schema, RLS, triggers, view, grants
│   │   ├── 002_seed_hbb_samples.sql     # 29 verified ClinVar HBB variants (17 Pathogenic, 12 Benign)
│   │   ├── 003_quantum_jobs_and_ru_budget.sql  # Incremental migration for existing setups
│   │   └── 004_grant_service_role.sql   # Standalone fix for 42501 permission denied errors
│   ├── data/                            # ClinVar HBB, UCI Promoter, UCI Splice, Grover demo data
│   ├── results/                         # Benchmark CSVs, plots, and hardware checkpoints
│   ├── src/                             # Standalone research/training/hardware CLI scripts
│   ├── tests/                           # Backend unit tests (mocked Supabase & IBM)
│   ├── PROJECT_REPORT.md                # Research benchmarks & caveats
│   ├── requirements.txt                 # Python dependencies
│   └── .env.example                     # Backend env variable template
├── frontend/
│   ├── src/
│   │   ├── App.tsx                      # Auth gate, session bootstrap, tab routing
│   │   ├── index.css                    # Light & obsidian dark OKLCH theme tokens
│   │   ├── lib/api.ts                   # Typed backend fetch client (credentials: include)
│   │   └── components/
│   │       ├── auth-card.tsx            # Sign in, Register, and email verification card
│   │       ├── site-header.tsx          # Tab nav (Dashboard, Live Test), far-right History, Profile menu
│   │       ├── dashboard-view.tsx       # Animated SVG pipeline flowchart + step-by-step guide
│   │       ├── live-test-view.tsx       # 3-mode variant form + pre-loaded HBB sample picker
│   │       ├── result-dialog.tsx        # Near-fullscreen result modal + 30s auto-poll timer
│   │       ├── quantum-jobs-view.tsx    # RU credit balance, quantum job history, all runs
│   │       ├── profile-settings-dialog.tsx  # Profile edit & encrypted IBM env settings popup
│   │       └── ui/                      # Customized shadcn/ui (Base UI) components
│   ├── legacy/                          # Archived static HTML/CSS showcase
│   └── .env.example                     # Frontend env variable template (backend URL only)
└── README.md
```

---

## Prerequisites

- **Python 3.12+** (virtual environment in `backend/.venv`)
- **Node.js 20+** and `npm`
- A **Supabase** project
- *(Optional, for Q-Hardware mode only)* An **IBM Quantum Platform** account with an API key and instance CRN

---

## Environment Variables

Copy the example templates—never commit real `.env` files (both are gitignored).

### Backend (`backend/.env`)

See [backend/.env.example](backend/.env.example):

| Variable | Required | Purpose |
| --- | :---: | --- |
| `SUPABASE_URL` | Yes | Supabase project URL (`https://<ref>.supabase.co`) |
| `SUPABASE_SERVICE_ROLE_KEY` | Yes | Server-only `service_role` or `sb_secret_...` key |
| `CREDENTIALS_ENCRYPTION_KEY` | Yes (for IBM creds) | Secret used for Fernet encryption of per-user IBM credentials (back this up safely!) |
| `IBM_QUANTUM_API_KEY` | Optional | Used by standalone CLI scripts in `backend/src/` |
| `IBM_QUANTUM_CRN` | Optional | Used by standalone CLI scripts in `backend/src/` |
| `FRONTEND_URL` | Optional | Allowed origin for CORS/CSRF check (default: `http://localhost:5173`) |
| `CORS_ORIGINS` | Optional | Comma-separated extra allowed origins |
| `COOKIE_SECURE` | Optional | `false` for local HTTP, `true` in HTTPS production |
| `COOKIE_SAMESITE` | Optional | `lax` (default), `strict`, or `none` |

### Frontend (`frontend/.env`)

See [frontend/.env.example](frontend/.env.example):

```env
VITE_API_BASE_URL=http://localhost:8000
```

Do **not** add any Supabase or IBM keys to `frontend/.env`.

---

## Supabase Database Setup

Run the SQL files in **Supabase → SQL Editor** in order:

1. **Fresh project:**
   - [backend/sql/001_schema.sql](backend/sql/001_schema.sql) — creates `profiles` (default `10.0000` RU budget), `user_quantum_credentials` (locked to `service_role` only), `hbb_samples`, `classification_runs`, `quantum_jobs`, the `user_quantum_ru_summary` view (`security_invoker = true`), triggers in the unexposed `private` schema, RLS policies, and explicit `service_role` grants.
   - [backend/sql/002_seed_hbb_samples.sql](backend/sql/002_seed_hbb_samples.sql) — seeds the **29 real ClinVar *HBB* variants** (17 Pathogenic, 12 Benign) correctly classified across all three pipelines.
2. **Existing project created before `quantum_jobs` / grants:**
   - Run [backend/sql/003_quantum_jobs_and_ru_budget.sql](backend/sql/003_quantum_jobs_and_ru_budget.sql) (idempotent upgrade) and [backend/sql/004_grant_service_role.sql](backend/sql/004_grant_service_role.sql) if you hit `42501: permission denied for table profiles`.

---

## Email Link Verification Setup (Supabase)

Registration uses **email confirmation link verification** (no custom domain required—`http://localhost:5173` works directly).

Configure this in **Supabase Dashboard**:

1. Go to **Authentication → URL Configuration**:
   - **Site URL:** `http://localhost:5173`
   - **Redirect URLs:** add `http://localhost:5173`
2. Go to **Authentication → Providers → Email**:
   - Keep **Confirm email** enabled.
3. Go to **Authentication → Email Templates → Confirm signup**:
   - For automatic backend verification + sign-in (sets HttpOnly cookies without putting tokens in the URL hash or `localStorage`), use:

```html
<h2>Confirm your Quantum HBB Genomics account</h2>

<p>Click the button below to verify your email address:</p>

<p>
  <a href="{{ .SiteURL }}/?token_hash={{ .TokenHash }}&type=signup">
    Confirm your email
  </a>
</p>
```

> **Note:** If you keep Supabase's default `{{ .ConfirmationURL }}` template instead, clicking the link still marks the user verified in Supabase—you'll just return to `http://localhost:5173` and click **Sign in** once, because the frontend intentionally does not read `#access_token=...` URL hashes.
>
> Supabase's built-in email sender has low rate limits meant for development/testing. Configure custom **SMTP** in **Project Settings → Authentication → SMTP** before opening public registration.

---

## Running Locally (Windows PowerShell)

Open two terminals and keep both on **`localhost`** so CORS and `SameSite=Lax` HttpOnly cookies align.

### Terminal 1 — Backend
```powershell
Set-Location D:\hesritha\q\backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host localhost --port 8000
```
Health check: `http://localhost:8000/api/health` → `{"status":"ok","supabase_configured":true}`
Interactive OpenAPI docs: `http://localhost:8000/docs`

> If installing packages inside `backend/.venv`, use `.\.venv\Scripts\python.exe -m pip install -r requirements.txt` (if `.venv` was moved, `python.exe -m pip` avoids stale launcher paths in `pip.exe` / `activate.ps1`).

### Terminal 2 — Frontend
```powershell
Set-Location D:\hesritha\q\frontend
npm install
npm run dev
```
Open **`http://localhost:5173`**. Press **`d`** (or click the sun/moon button) to toggle between Light and Obsidian Dark themes.

---

## API Reference

All mutating `POST`/`PUT`/`PATCH`/`DELETE` routes enforce an `Origin` check against `ALLOWED_ORIGINS`.

### Health & Authentication (`/api/auth`)

| Method | Path | Auth | Description |
| --- | --- | :---: | --- |
| `GET` | `/api/health` | No | Service status & `supabase_configured` flag |
| `POST` | `/api/auth/register` | No | Register `{ name, email, password }` (sends verification link email) |
| `POST` | `/api/auth/verify` | No | Verify `{ type: "signup", token_hash }` from email link (sets HttpOnly cookies) |
| `POST` | `/api/auth/resend-verification` | No | Resend verification email (non-enumerating response) |
| `POST` | `/api/auth/login` | No | Sign in `{ email, password }` (sets HttpOnly cookies; `403` if unverified) |
| `GET` | `/api/auth/me` | Cookie | Current user (auto-refreshes expired access cookie via refresh cookie) |
| `POST` | `/api/auth/logout` | Cookie | Signs out best-effort and clears both cookies |

### Workspace, Samples, Classification & RU Ledger (`/api`)

| Method | Path | Auth | Description |
| --- | --- | :---: | --- |
| `GET` | `/api/workspace/summary` | Cookie | RU balance summary, credentials status (masked), model metadata |
| `PATCH` | `/api/profile` | Cookie | Update display `full_name` (cannot modify `default_ru_budget`) |
| `GET` | `/api/quantum-credentials` | Cookie | Masked status only (`key_hint`, backend, cap, `last_verified_at`) |
| `PUT` | `/api/quantum-credentials` | Cookie | Encrypt & save IBM API key, CRN, preferred backend, and RU cap |
| `POST` | `/api/quantum-credentials/verify` | Cookie | Check live connectivity & queue depth on IBM backend |
| `DELETE` | `/api/quantum-credentials` | Cookie | Delete saved IBM credentials |
| `GET` | `/api/samples` | Cookie | Load pre-seeded ClinVar *HBB* variants |
| `POST` | `/api/classify` | Cookie | Run `classical`, `quantum_sim`, or budget-gated `quantum_hardware` |
| `GET` | `/api/classification-runs` | Cookie | User run history across all 3 modes |
| `GET` | `/api/quantum-jobs` | Cookie | Computed IBM hardware jobs + live RU credit summary |
| `POST` | `/api/quantum-jobs/{job_id}/refresh` | Cookie | Poll IBM Quantum status, results, and posted RU usage |

---

## Security Design

- **No browser-side secrets:** Only `VITE_API_BASE_URL` lives in the frontend. Supabase Auth JWTs are stored exclusively in `HttpOnly`, `SameSite=Lax` cookies (`qhb_access_token`, `qhb_refresh_token`) and never returned in JSON bodies.
- **Encrypted user credentials:** IBM API keys and CRNs are encrypted with Fernet (`CREDENTIALS_ENCRYPTION_KEY`) before insertion into `public.user_quantum_credentials`. Direct `anon`/`authenticated` access to that table is revoked.
- **Zero-leakage ML features:** `clinical_significance`, `review_status`, and `traits` are excluded from model features; scalers, PCA, and vocabularies fit strictly on the training fold.
- **RU budget guardrails:** Hardware submissions check both per-job `max_ru_cap` and live `ru_remaining` (derived from `profiles.default_ru_budget - ru_spent - ru_reserved`) before sending circuits to IBM. `DELETE` on `quantum_jobs` is revoked for authenticated users.
- **Dashboard note:** The **Dashboard** page intentionally presents only interactive architecture flowcharts and step-by-step explanations (no benchmark accuracy metrics).

---

## Testing & Build Checks

```powershell
# Backend unit tests (mocked Supabase & IBM hardware)
Set-Location D:\hesritha\q\backend
.\.venv\Scripts\python.exe -m unittest discover -s tests -v

# Frontend typecheck, lint, and production build
Set-Location D:\hesritha\q\frontend
npm run typecheck
npm run lint
npm run build
```

---

## Research Scripts & Reports

For offline benchmarking scripts, datasets (UCI Promoter, UCI Splice-junction, NCBI ClinVar *HBB*, Grover read-mapping demo), and detailed experiment results, see [backend/PROJECT_REPORT.md](backend/PROJECT_REPORT.md).

---

## Production Deployment Checklist

- Set `COOKIE_SECURE=true`, `FRONTEND_URL=https://<your-frontend>`, and `CORS_ORIGINS` as needed on the backend.
- Set `VITE_API_BASE_URL=https://<your-backend>` on the frontend.
- Configure custom **SMTP** in Supabase Auth for reliable verification email delivery.
- Store a secure backup of `CREDENTIALS_ENCRYPTION_KEY` outside the repo—losing it makes existing encrypted IBM credentials undecryptable.
- If serving the frontend and backend on different top-level domains, adjust `COOKIE_SAMESITE=none` with `COOKIE_SECURE=true` (or proxy `/api` through the same origin).
