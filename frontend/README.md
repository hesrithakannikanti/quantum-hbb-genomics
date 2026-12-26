# Quantum HBB Genomics — Frontend

React 19 + TypeScript + Vite 8 + Tailwind CSS v4 + **shadcn/ui (Base UI)** web interface for **Quantum HBB Genomics**.

Every request goes exclusively through the FastAPI backend configured via **`VITE_API_BASE_URL`**. The browser stores **no** Supabase keys, IBM tokens, or JWTs—sessions use `HttpOnly` cookies (`credentials: "include"`).

For the full monorepo overview, see the root [README.md](../README.md). For API details, see [backend/README.md](../backend/README.md).

---

## Structure

```text
frontend/
├── index.html                           # Page shell (title: Quantum HBB Genomics)
├── components.json                      # shadcn/ui config (style: base-nova, icons: lucide)
├── vite.config.ts                       # Vite + Tailwind v4 + @/* path alias
├── .env.example                         # Frontend env template (VITE_API_BASE_URL only)
├── legacy/                              # Archived static HTML/CSS demo site
└── src/
    ├── main.tsx                         # Root render (ThemeProvider + TooltipProvider)
    ├── index.css                        # Light & obsidian-dark OKLCH semantic tokens + pipeline animations
    ├── App.tsx                          # Auth gate, email-link verification, tab state, settings dialog
    ├── lib/
    │   ├── api.ts                       # Typed backend fetch client (credentials: include)
    │   └── utils.ts                     # cn() helper
    └── components/
        ├── auth-card.tsx                # Sign in, Register, and email-link verification card
        ├── site-header.tsx              # Tab nav (Dashboard, Live Test), far-right History, RU badge, Profile menu
        ├── dashboard-view.tsx           # Wide animated SVG pipeline flowchart + hover tips + step-by-step guide
        ├── live-test-view.tsx           # Centered 3-mode variant form + searchable pre-loaded HBB samples
        ├── result-dialog.tsx            # Near-fullscreen result modal with 30s auto-poll timer for IBM jobs
        ├── quantum-jobs-view.tsx        # RU credit balance, quantum hardware jobs, and all runs history
        ├── profile-settings-dialog.tsx  # Profile edit & encrypted IBM Quantum env settings popup
        ├── theme-provider.tsx           # Light/Dark/System theme manager (`d` shortcut)
        └── ui/                          # Customized shadcn/ui components (Base UI primitives)
```

---

## Setup & Environment

### 1. Install Dependencies

From `frontend/`:

```powershell
npm install
```

### 2. Environment Variable (`frontend/.env`)

Copy [`.env.example`](.env.example) to `frontend/.env` (gitignored by the root `.gitignore`):

```env
VITE_API_BASE_URL=http://localhost:8000
```

Keep both frontend (`http://localhost:5173`) and backend (`http://localhost:8000`) on **`localhost`** so CORS and `SameSite=Lax` HttpOnly cookies match.

---

## Scripts

```powershell
Set-Location D:\hesritha\q\frontend

npm run dev        # Start Vite dev server at http://localhost:5173
npm run typecheck  # TypeScript check (tsc --noEmit)
npm run lint       # ESLint check
npm run format     # Prettier format for *.{ts,tsx}
npm run build      # Typecheck + production bundle into frontend/dist/
npm run preview    # Preview built dist/ locally
```

---

## Screens & UX Flow

1. **Auth (`auth-card.tsx`):** Sign in / Register tabs with accessible validation, show/hide password toggles, unverified-login resend prompt, and email confirmation link verification (`?token_hash=...&type=signup|email` stripped immediately from the URL).
2. **Dashboard (`dashboard-view.tsx`):** Direct landing page after login with a full-width animated SVG pipeline flowchart (play/pause, brief hover tips, click-to-jump) and a step-by-step explanation below. Intentionally omits accuracy numbers.
3. **Live Test (`live-test-view.tsx` + `result-dialog.tsx`):**
   - Focused single card to pick **Classical**, **Q-Simulator**, or **Q-Hardware**, plus searchable/filterable pre-loaded *HBB* samples underneath.
   - Clicking **Check Variant** opens a near-fullscreen modal showing instant predictions + quantum kernel overlap bars for Classical/Simulator, or a **30-second countdown timer that auto-polls IBM Quantum** until completion for Hardware jobs.
4. **History (`quantum-jobs-view.tsx`):** Located at the far right of the header. Shows the live **RU Credit Balance** (`10.0000 RU` default minus spent and reserved), **Quantum Hardware Jobs** (with **Watch / View** modal), and **All Classification Runs**.
5. **Profile Menu (`profile-settings-dialog.tsx`):** Avatar dropdown on the far right opens a popup with **Profile & RU Balance** (edit full name), **Quantum Env Settings** (save/verify/remove encrypted IBM API key, CRN, preferred backend, and RU safety cap), and **Sign out**.

---

## Theming & shadcn/ui

All colors flow through semantic OKLCH CSS variables in [src/index.css](src/index.css) with dedicated tokens for both **Light** and **Dark (obsidian black)** modes:

- `--primary` (teal-cyan) — brand, CTAs, active tabs
- `--quantum` (cobalt-violet) — Q-Simulator, qubit/RU indicators, kernel chart
- `--classical` (slate-blue) — classical pipeline branch
- `--success` (emerald) — Benign labels, completed/verified states, Supabase ledger
- `--warning` (amber) — queued/running IBM jobs, hardware branch, unset-credential notices
- `--destructive` (crimson) — Pathogenic labels, failures, destructive actions

Press **`d`** (when not typing in an input) or click the sun/moon icon in the header to toggle themes.

To add more shadcn/ui components from `frontend/`:

```powershell
npx shadcn@latest add <component>
```
