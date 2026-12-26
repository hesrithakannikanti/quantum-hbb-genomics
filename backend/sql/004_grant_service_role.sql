-- Quantum HBB Genomics — Grant backend service_role privileges (Fix for 42501)
-- Run this in Supabase SQL Editor if you see:
--   "permission denied for table profiles" (or any other table/view/sequence).
-- Keeps anon locked out and user_quantum_credentials hidden from authenticated users.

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
