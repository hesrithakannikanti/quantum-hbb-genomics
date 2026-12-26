# Quantum HBB Genomics — Backend

FastAPI backend powering authentication, encrypted per-user IBM Quantum credentials, pre-loaded NCBI ClinVar *HBB* test samples, three-mode variant classification (Classical ML, 6-qubit Quantum Simulator, and IBM Quantum Hardware), and Supabase RU credit accounting.

For the full monorepo overview, see the root [README.md](../README.md). For research benchmarks and methodology, see [PROJECT_REPORT.md](PROJECT_REPORT.md).

---

## Structure

```text
backend/
├── app/
│   ├── main.py                  # FastAPI app, lifespan (shared httpx client + ML engine), CORS
│   ├── config.py                # pydantic-settings config loaded from backend/.env
│   ├── dependencies.py          # HttpOnly cookie session auth + shared DI providers
│   ├── routers/
│   │   ├── auth.py              # /api/auth/* (register, login, verify, resend, me, logout)
│   │   └── workspace.py         # /api/* (profile, summary, credentials, samples, classify, jobs)
│   ├── schemas/
│   │   ├── auth.py              # Auth request/response Pydantic v2 models
│   │   └── workspace.py         # Profile, credentials, samples, runs, quantum jobs models
│   └── services/
│       ├── supabase_auth.py     # Async GoTrue REST client (/auth/v1/*)
│       ├── supabase_db.py       # Async PostgREST client (/rest/v1/* via service_role)
│       ├── crypto.py            # Fernet encryption/decryption + masked key hints
│       ├── ml_engine.py         # Lazy clean-split trainer (LogReg, RF, RBF SVM, 6q QSVC)
│       └── quantum_hardware.py  # IBM Quantum verify, SamplerV2 submit, and job polling
├── sql/
│   ├── 001_schema.sql                       # Complete schema, RLS, triggers, RU view, grants
│   ├── 002_seed_hbb_samples.sql             # 29 real ClinVar HBB variants (17 Pathogenic, 12 Benign)
│   ├── 003_quantum_jobs_and_ru_budget.sql   # Incremental upgrade for existing DBs
│   └── 004_grant_service_role.sql           # Fix for 42501 permission denied errors
├── data/                        # ClinVar HBB, UCI Promoter, UCI Splice, Grover demo datasets
├── results/                     # Benchmark CSVs, PNG charts, and hardware checkpoints
├── src/                         # Standalone CLI training, audit, and hardware experiment scripts
├── tests/
│   ├── test_auth_api.py         # Auth routes & cookie/origin checks (mocked Supabase)
│   └── test_workspace_api.py    # Crypto, ML/QSVC engine, profile, creds & RU guards
├── PROJECT_REPORT.md            # Experiment report & benchmark caveats
├── requirements.txt             # Python dependencies
├── test_quantum.py              # Quick IBM Quantum connection sanity script
└── .env.example                 # Required env variable names
```

---

## Setup & Environment

### 1. Virtual Environment & Dependencies

From `backend/`:

```powershell
# Only needed if creating a fresh environment
python -m venv .venv

# Install / sync packages
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

> Using `.\.venv\Scripts\python.exe -m ...` works cleanly even if `.venv` was moved (avoiding stale launcher paths inside `pip.exe` or `activate.ps1`).

### 2. Environment Variables (`backend/.env`)

Copy [`.env.example`](.env.example) to `backend/.env` (gitignored by the root `.gitignore`):

| Variable | Required | Description |
| --- | :---: | --- |
| `SUPABASE_URL` | Yes | Supabase project URL (`https://<ref>.supabase.co`) |
| `SUPABASE_SERVICE_ROLE_KEY` | Yes | Server-only `service_role` JWT or `sb_secret_...` key |
| `CREDENTIALS_ENCRYPTION_KEY` | Yes (for IBM creds) | Secret used by [crypto.py](app/services/crypto.py) to Fernet-encrypt per-user IBM credentials (accepts standard Fernet keys or derives a 32-byte key via SHA-256). Keep a safe private backup! |
| `IBM_QUANTUM_API_KEY` | Optional | Used by standalone scripts in `backend/src/` and `test_quantum.py` |
| `IBM_QUANTUM_CRN` | Optional | IBM instance CRN for standalone scripts (`channel="ibm_quantum_platform"`) |
| `FRONTEND_URL` | Optional | Primary allowed origin for CORS & `Origin` checks (default: `http://localhost:5173`) |
| `CORS_ORIGINS` | Optional | Extra comma-separated allowed origins |
| `COOKIE_SECURE` | Optional | `false` locally (HTTP), `true` in production (HTTPS) |
| `COOKIE_SAMESITE` | Optional | `lax` (default), `strict`, or `none` |

---

## Supabase SQL Migrations

Run in **Supabase → SQL Editor**:

1. **Fresh setup:** [sql/001_schema.sql](sql/001_schema.sql), then [sql/002_seed_hbb_samples.sql](sql/002_seed_hbb_samples.sql).
2. **Upgrading an earlier schema:** run [sql/003_quantum_jobs_and_ru_budget.sql](sql/003_quantum_jobs_and_ru_budget.sql) + [sql/002_seed_hbb_samples.sql](sql/002_seed_hbb_samples.sql).
3. **If you encounter `42501: permission denied for table profiles`:** run [sql/004_grant_service_role.sql](sql/004_grant_service_role.sql) (Postgres grants are separate from RLS bypass).

Tables and views created:
- `public.profiles` — display info + `default_ru_budget` (`10.0000` default; authenticated users cannot update their own RU budget).
- `public.user_quantum_credentials` — Fernet-encrypted `encrypted_api_key` and `encrypted_instance_crn`, `key_hint`, `preferred_backend`, `max_ru_cap`. Access revoked from `public`, `anon`, and `authenticated`.
- `public.hbb_samples` — 29 real NCBI ClinVar *HBB* variants (`17 Pathogenic`, `12 Benign`) verified across all three pipelines. `traits` and `review_status` are display-only and excluded from ML features.
- `public.classification_runs` — run history across `classical`, `quantum_sim`, and `quantum_hardware`.
- `public.quantum_jobs` — dedicated IBM hardware job log with `ibm_job_id`, circuit/shot counts, `ru_estimated`, `ru_used`, `ru_source` (`estimated` | `ibm_posted`), and raw `computed_result` JSON.
- `public.user_quantum_ru_summary` — `SECURITY INVOKER` view calculating `ru_budget`, `ru_spent`, `ru_reserved`, and `ru_remaining` dynamically.

---

## Running & Testing

```powershell
Set-Location D:\hesritha\q\backend

# Start FastAPI dev server
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host localhost --port 8000

# Run unit tests (mocked Supabase & IBM hardware)
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

- Health check: `http://localhost:8000/api/health`
- Interactive Swagger docs: `http://localhost:8000/docs`

---

## Three Classification Modes (`POST /api/classify`)

All models train lazily once in memory on the zero-leakage 5-fold `StratifiedGroupKFold` (`random_state=42`, grouped by `variation_name`) split of `data/clinvar_hbb/ncbi_clinvar_hbb_clean.csv`:

1. **`classical`** — `logistic_regression` (standardized full features), `random_forest` (raw features), or `rbf_svm_6pca` (6 PCA coordinates).
2. **`quantum_sim`** — exact 6-qubit `ZZFeatureMap(reps=1, entanglement="linear")` statevector fidelity kernel `K(x, y) = |⟨φ(x)|φ(y)⟩|²` with precomputed-kernel SVM. Instant CPU execution, zero RU cost.
3. **`quantum_hardware`** — builds compute-uncompute overlap circuits `ZZ(x)·ZZ†(xᵢ)` against each training support vector, checks `max_ru_cap` and `ru_remaining`, reserves estimated RU immediately in `quantum_jobs`, submits via `SamplerV2` in a background task, and polls status/results/posted RU via `POST /api/quantum-jobs/{job_id}/refresh`.

---

## Standalone Research Scripts (`backend/src/`)

Run from `backend/` using `.\.venv\Scripts\python.exe`:
- `src/fetch_ncbi_clinvar_hbb.py` — fetch *HBB* variants from NCBI ClinVar E-utilities (no API key needed).
- `src/train_ncbi_qsvc_vqc.py` — ClinVar *HBB* benchmark (Classical vs QSVC vs VQC, 8 qubits).
- `src/train_dna_classifiers.py` — UCI Promoter benchmark (4-qubit QSVC).
- `src/train_splice_classifiers.py` — UCI Splice-junction benchmark (6-qubit QSVC).
- `src/clean_and_dryrun_clinvar.py` — clean grouped split & noisy Aer dry runs.
- `src/run_clean_6q_ibm_qsvc.py` — budget-gated 6-qubit IBM QSVC hardware evaluation.
- `src/quantum_variant_calling.py` — Grover search read-mapping demo.
