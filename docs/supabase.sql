-- Optional lead table used by save_lead (insert-only for the anon/publishable key).
create table if not exists public.travel_leads (
  id bigint generated always as identity primary key,
  created_at timestamptz not null default now(),
  product text not null,
  title text,
  details jsonb
);
alter table public.travel_leads enable row level security;
create policy "anon can insert leads" on public.travel_leads for insert to anon with check (true);
