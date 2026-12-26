-- Quantum HBB Genomics — Supabase Postgres Schema (Complete)
-- Run this in Supabase SQL Editor (Project -> SQL Editor -> New query).
-- If you already ran an earlier version of 001_schema.sql, run
-- 003_quantum_jobs_and_ru_budget.sql instead (both are idempotent).
-- All browser requests go through the FastAPI backend (service_role / sb_secret_).
-- RLS is enabled on every exposed table/view in `public` as defense-in-depth.

-- 1. Private schema for trigger helpers (not exposed via Data API)
create schema if not exists private;

create or replace function private.set_updated_at()
returns trigger
language plpgsql
security invoker
set search_path = ''
as $$
begin
  new.updated_at := now();
  return new;
end;
$$;

-- 2. User profiles (default 10.0000 RU credit budget per user)
create table if not exists public.profiles (
  user_id uuid primary key references auth.users (id) on delete cascade,
  full_name text not null,
  email text not null,
  default_ru_budget numeric(10, 4) not null default 10.0000
    check (default_ru_budget >= 0 and default_ru_budget <= 10000),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- Safe upgrade if table already existed without default_ru_budget
alter table public.profiles
  add column if not exists default_ru_budget numeric(10, 4) not null default 10.0000;

drop trigger if exists profiles_set_updated_at on public.profiles;
create trigger profiles_set_updated_at
  before update on public.profiles
  for each row execute function private.set_updated_at();

alter table public.profiles enable row level security;

drop policy if exists "profiles_select_own" on public.profiles;
create policy "profiles_select_own"
  on public.profiles for select
  to authenticated
  using ((select auth.uid()) = user_id);

drop policy if exists "profiles_update_own" on public.profiles;
create policy "profiles_update_own"
  on public.profiles for update
  to authenticated
  using ((select auth.uid()) = user_id)
  with check ((select auth.uid()) = user_id);

revoke all on public.profiles from anon;
revoke insert, delete on public.profiles from authenticated;
grant select, update (full_name) on public.profiles to authenticated;

-- Auto-create profile row on new auth.users signup
create or replace function private.handle_new_user()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  insert into public.profiles (user_id, full_name, email, default_ru_budget)
  values (
    new.id,
    coalesce(
      nullif(trim(new.raw_user_meta_data ->> 'full_name'), ''),
      split_part(coalesce(new.email, ''), '@', 1)
    ),
    coalesce(new.email, ''),
    10.0000
  )
  on conflict (user_id) do nothing;
  return new;
end;
$$;

revoke execute on function private.handle_new_user() from public, anon, authenticated;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created
  after insert on auth.users
  for each row execute function private.handle_new_user();

insert into public.profiles (user_id, full_name, email, default_ru_budget)
select
  u.id,
  coalesce(
    nullif(trim(u.raw_user_meta_data ->> 'full_name'), ''),
    split_part(coalesce(u.email, ''), '@', 1)
  ),
  coalesce(u.email, ''),
  10.0000
from auth.users u
on conflict (user_id) do nothing;

-- 3. Per-user quantum cloud connection variables (backend-only access!)
-- Values are Fernet-encrypted by FastAPI using CREDENTIALS_ENCRYPTION_KEY.
create table if not exists public.user_quantum_credentials (
  user_id uuid primary key references auth.users (id) on delete cascade,
  provider text not null default 'ibm_quantum_platform'
    check (provider in ('ibm_quantum_platform')),
  encrypted_api_key text not null,
  encrypted_instance_crn text not null,
  key_hint text not null,
  preferred_backend text not null default 'ibm_fez',
  max_ru_cap numeric(8, 4) not null default 1.0000
    check (max_ru_cap > 0 and max_ru_cap <= 100),
  is_active boolean not null default true,
  last_verified_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

drop trigger if exists user_quantum_credentials_set_updated_at on public.user_quantum_credentials;
create trigger user_quantum_credentials_set_updated_at
  before update on public.user_quantum_credentials
  for each row execute function private.set_updated_at();

alter table public.user_quantum_credentials enable row level security;
revoke all on public.user_quantum_credentials from public, anon, authenticated;

-- 4. Pre-loaded real NCBI ClinVar HBB test samples for the live test page
-- traits and review_status are stored for display only and EXCLUDED from ML features.
create table if not exists public.hbb_samples (
  id bigint generated always as identity primary key,
  clinvar_id bigint not null unique,
  variation_name text not null,
  variant_type text not null,
  chromosome text not null default '11',
  start_grch38 bigint not null,
  stop_grch38 bigint,
  variant_length bigint not null check (variant_length >= 1),
  molecular_consequence text not null default '',
  traits text,
  review_status text,
  ground_truth_label text not null check (ground_truth_label in ('Pathogenic', 'Benign')),
  test_index integer,
  classical_prediction text check (classical_prediction in ('Pathogenic', 'Benign')),
  quantum_sim_prediction text check (quantum_sim_prediction in ('Pathogenic', 'Benign')),
  quantum_hw_prediction text check (quantum_hw_prediction in ('Pathogenic', 'Benign')),
  classical_correct boolean,
  quantum_sim_correct boolean,
  quantum_hw_correct boolean,
  all_three_correct boolean generated always as (
    coalesce(classical_correct, false)
    and coalesce(quantum_sim_correct, false)
    and coalesce(quantum_hw_correct, false)
  ) stored,
  is_featured boolean not null default true,
  created_at timestamptz not null default now()
);

create index if not exists hbb_samples_featured_label_idx
  on public.hbb_samples (ground_truth_label)
  where all_three_correct = true and is_featured = true;

alter table public.hbb_samples enable row level security;

drop policy if exists "hbb_samples_select_authenticated" on public.hbb_samples;
create policy "hbb_samples_select_authenticated"
  on public.hbb_samples for select
  to authenticated
  using (true);

revoke all on public.hbb_samples from public, anon;
revoke insert, update, delete on public.hbb_samples from authenticated;
grant select on public.hbb_samples to authenticated;

-- 5. Classification run history across all 3 modes
create table if not exists public.classification_runs (
  id bigint generated always as identity primary key,
  user_id uuid not null references auth.users (id) on delete cascade,
  sample_id bigint references public.hbb_samples (id) on delete set null,
  mode text not null check (mode in ('classical', 'quantum_sim', 'quantum_hardware')),
  model_name text not null,
  input_features jsonb not null,
  predicted_label text check (predicted_label in ('Pathogenic', 'Benign')),
  confidence numeric(6, 5) check (confidence is null or (confidence >= 0 and confidence <= 1)),
  expected_label text check (expected_label is null or expected_label in ('Pathogenic', 'Benign')),
  is_correct boolean,
  status text not null default 'completed'
    check (status in ('queued', 'running', 'completed', 'failed', 'cancelled')),
  ibm_backend text,
  ibm_job_ids text[] not null default '{}',
  shots integer check (shots is null or shots > 0),
  ru_used numeric(10, 6) check (ru_used is null or ru_used >= 0),
  latency_ms integer check (latency_ms is null or latency_ms >= 0),
  details jsonb not null default '{}'::jsonb,
  error_message text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  completed_at timestamptz
);

create index if not exists classification_runs_user_created_idx
  on public.classification_runs (user_id, created_at desc);

create index if not exists classification_runs_sample_id_idx
  on public.classification_runs (sample_id)
  where sample_id is not null;

create index if not exists classification_runs_pending_idx
  on public.classification_runs (status, created_at)
  where status in ('queued', 'running');

drop trigger if exists classification_runs_set_updated_at on public.classification_runs;
create trigger classification_runs_set_updated_at
  before update on public.classification_runs
  for each row execute function private.set_updated_at();

alter table public.classification_runs enable row level security;

drop policy if exists "classification_runs_select_own" on public.classification_runs;
create policy "classification_runs_select_own"
  on public.classification_runs for select
  to authenticated
  using ((select auth.uid()) = user_id);

drop policy if exists "classification_runs_insert_own" on public.classification_runs;
create policy "classification_runs_insert_own"
  on public.classification_runs for insert
  to authenticated
  with check ((select auth.uid()) = user_id);

drop policy if exists "classification_runs_update_own" on public.classification_runs;
create policy "classification_runs_update_own"
  on public.classification_runs for update
  to authenticated
  using ((select auth.uid()) = user_id)
  with check ((select auth.uid()) = user_id);

drop policy if exists "classification_runs_delete_own" on public.classification_runs;
create policy "classification_runs_delete_own"
  on public.classification_runs for delete
  to authenticated
  using ((select auth.uid()) = user_id);

revoke all on public.classification_runs from public, anon;
grant select, insert, update, delete on public.classification_runs to authenticated;

-- 6. Computed quantum hardware job results & RU credit accounting
-- Tracks every submitted quantum job, posted/estimated RU usage, and raw results
-- so remaining RU balance is always derived directly from previous jobs.
create table if not exists public.quantum_jobs (
  id bigint generated always as identity primary key,
  user_id uuid not null references auth.users (id) on delete cascade,
  run_id bigint references public.classification_runs (id) on delete set null,
  sample_id bigint references public.hbb_samples (id) on delete set null,
  provider text not null default 'ibm_quantum_platform'
    check (provider in ('ibm_quantum_platform')),
  backend_name text not null,
  ibm_job_id text,
  job_type text not null default 'qsvc_kernel_inference'
    check (job_type in ('qsvc_kernel_inference', 'qsvc_batch_eval', 'connection_check', 'other')),
  n_qubits integer not null default 6 check (n_qubits >= 1 and n_qubits <= 256),
  n_circuits integer not null check (n_circuits >= 1),
  shots integer not null default 64 check (shots >= 1 and shots <= 100000),
  status text not null default 'queued'
    check (status in ('queued', 'running', 'completed', 'failed', 'cancelled')),
  ru_estimated numeric(10, 6) not null default 0 check (ru_estimated >= 0),
  ru_used numeric(10, 6) check (ru_used is null or ru_used >= 0),
  ru_source text not null default 'estimated'
    check (ru_source in ('estimated', 'ibm_posted')),
  input_features jsonb not null default '{}'::jsonb,
  computed_result jsonb not null default '{}'::jsonb,
  error_message text,
  submitted_at timestamptz not null default now(),
  completed_at timestamptz,
  updated_at timestamptz not null default now()
);

create index if not exists quantum_jobs_user_submitted_idx
  on public.quantum_jobs (user_id, submitted_at desc);

create index if not exists quantum_jobs_run_id_idx
  on public.quantum_jobs (run_id)
  where run_id is not null;

create index if not exists quantum_jobs_sample_id_idx
  on public.quantum_jobs (sample_id)
  where sample_id is not null;

create index if not exists quantum_jobs_ibm_job_id_idx
  on public.quantum_jobs (ibm_job_id)
  where ibm_job_id is not null;

create index if not exists quantum_jobs_active_idx
  on public.quantum_jobs (user_id, status)
  where status in ('queued', 'running');

drop trigger if exists quantum_jobs_set_updated_at on public.quantum_jobs;
create trigger quantum_jobs_set_updated_at
  before update on public.quantum_jobs
  for each row execute function private.set_updated_at();

alter table public.quantum_jobs enable row level security;

drop policy if exists "quantum_jobs_select_own" on public.quantum_jobs;
create policy "quantum_jobs_select_own"
  on public.quantum_jobs for select
  to authenticated
  using ((select auth.uid()) = user_id);

drop policy if exists "quantum_jobs_insert_own" on public.quantum_jobs;
create policy "quantum_jobs_insert_own"
  on public.quantum_jobs for insert
  to authenticated
  with check ((select auth.uid()) = user_id);

drop policy if exists "quantum_jobs_update_own" on public.quantum_jobs;
create policy "quantum_jobs_update_own"
  on public.quantum_jobs for update
  to authenticated
  using ((select auth.uid()) = user_id)
  with check ((select auth.uid()) = user_id);

revoke all on public.quantum_jobs from public, anon;
revoke delete on public.quantum_jobs from authenticated;
grant select, insert, update on public.quantum_jobs to authenticated;

-- 7. Live RU credit summary view (SECURITY INVOKER preserves caller RLS)
create or replace view public.user_quantum_ru_summary
with (security_invoker = true)
as
select
  p.user_id,
  p.default_ru_budget as ru_budget,
  coalesce(
    sum(coalesce(j.ru_used, case when j.status = 'completed' then j.ru_estimated else 0 end))
      filter (where j.status in ('completed', 'failed', 'cancelled')),
    0
  )::numeric(10, 6) as ru_spent,
  coalesce(
    sum(coalesce(j.ru_used, j.ru_estimated))
      filter (where j.status in ('queued', 'running')),
    0
  )::numeric(10, 6) as ru_reserved,
  (
    p.default_ru_budget
    - coalesce(
        sum(coalesce(j.ru_used, case when j.status = 'completed' then j.ru_estimated else 0 end))
          filter (where j.status in ('completed', 'failed', 'cancelled')),
        0
      )
    - coalesce(
        sum(coalesce(j.ru_used, j.ru_estimated))
          filter (where j.status in ('queued', 'running')),
        0
      )
  )::numeric(10, 6) as ru_remaining,
  count(j.id)::integer as total_jobs,
  count(j.id) filter (where j.status = 'completed')::integer as completed_jobs,
  count(j.id) filter (where j.status in ('queued', 'running'))::integer as active_jobs,
  count(j.id) filter (where j.status = 'failed')::integer as failed_jobs
from public.profiles p
left join public.quantum_jobs j on j.user_id = p.user_id
group by p.user_id, p.default_ru_budget;

revoke all on public.user_quantum_ru_summary from public, anon;
grant select on public.user_quantum_ru_summary to authenticated;

-- 8. Explicit grants for FastAPI backend role (service_role)
-- service_role bypasses RLS but still requires table/view/sequence/function grants
-- when Supabase Data API automatic exposure is disabled.
grant usage on schema public to service_role;
grant usage on schema private to service_role;
grant execute on function private.set_updated_at() to service_role;

grant select, insert, update, delete on table
  public.profiles,
  public.user_quantum_credentials,
  public.hbb_samples,
  public.classification_runs,
  public.quantum_jobs
to service_role;

grant select on public.user_quantum_ru_summary to service_role;

grant usage, select on all sequences in schema public to service_role;
