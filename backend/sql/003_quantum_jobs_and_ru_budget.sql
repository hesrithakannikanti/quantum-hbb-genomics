-- Quantum HBB Genomics — Incremental Migration 003
-- Use this if you ALREADY ran the earlier version of 001_schema.sql.
-- Safe to re-run (fully idempotent).

-- 1. Add default 10.0000 RU credit budget on public.profiles
alter table public.profiles
  add column if not exists default_ru_budget numeric(10, 4) not null default 10.0000;

do $$
begin
  if not exists (
    select 1 from pg_constraint where conname = 'profiles_default_ru_budget_check'
  ) then
    alter table public.profiles
      add constraint profiles_default_ru_budget_check
      check (default_ru_budget >= 0 and default_ru_budget <= 10000);
  end if;
end $$;

-- Prevent authenticated users from directly changing their own RU budget
revoke update on public.profiles from authenticated;
grant update (full_name) on public.profiles to authenticated;

-- Update signup trigger so new users receive the default 10.0000 RU budget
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

-- 2. Dedicated table for computed quantum job results & RU tracking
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

-- 3. Live RU credit summary view (SECURITY INVOKER preserves caller RLS)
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

-- 4. Explicit grants for FastAPI backend role (service_role)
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
