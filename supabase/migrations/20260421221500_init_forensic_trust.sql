create extension if not exists pgcrypto;

create or replace function public.set_updated_at()
returns trigger
language plpgsql
as $$
begin
  new.updated_at = timezone('utc', now());
  return new;
end;
$$;

create table if not exists public.profiles (
  id uuid primary key references auth.users (id) on delete cascade,
  display_name text,
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now())
);

create or replace function public.handle_new_user()
returns trigger
language plpgsql
security definer
set search_path = public
as $$
begin
  insert into public.profiles (id, display_name)
  values (
    new.id,
    coalesce(new.raw_user_meta_data ->> 'display_name', split_part(new.email, '@', 1))
  )
  on conflict (id) do nothing;

  return new;
end;
$$;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created
  after insert on auth.users
  for each row execute procedure public.handle_new_user();

create table if not exists public.media_assets (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users (id) on delete cascade,
  original_filename text not null,
  storage_bucket text not null,
  storage_path text not null,
  media_kind text not null check (media_kind in ('image', 'video')),
  mime_type text not null,
  size_bytes bigint not null check (size_bytes > 0),
  sha256 text,
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now())
);

create table if not exists public.analysis_sessions (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users (id) on delete cascade,
  media_asset_id uuid not null references public.media_assets (id) on delete cascade,
  status text not null check (status in ('pending', 'ready', 'running', 'completed', 'warning', 'failed')),
  verdict_label text check (
    verdict_label is null
    or verdict_label in (
      'real_camera_capture',
      'ai_generated',
      'manipulated',
      'replayed_from_screen',
      'suspicious',
      'inconclusive'
    )
  ),
  trust_score integer check (trust_score is null or (trust_score >= 0 and trust_score <= 100)),
  summary text,
  progress_percent integer not null default 0 check (progress_percent >= 0 and progress_percent <= 100),
  started_at timestamptz,
  completed_at timestamptz,
  last_error text,
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now())
);

create table if not exists public.layer_results (
  id uuid primary key default gen_random_uuid(),
  session_id uuid not null references public.analysis_sessions (id) on delete cascade,
  user_id uuid not null references auth.users (id) on delete cascade,
  layer_key text not null check (
    layer_key in (
      'l1_metadata',
      'l2_visual',
      'l3_physics',
      'l4_provenance',
      'l5_audio',
      'l6_scoring'
    )
  ),
  status text not null check (
    status in (
      'pending',
      'running',
      'completed',
      'warning',
      'failed',
      'unsupported',
      'not_applicable'
    )
  ),
  summary text not null,
  score_contribution numeric(6, 2) not null default 50,
  confidence numeric(5, 4) not null default 0.5,
  warnings jsonb not null default '[]'::jsonb,
  details jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now()),
  unique (session_id, layer_key)
);

create table if not exists public.evidence_items (
  id uuid primary key default gen_random_uuid(),
  session_id uuid not null references public.analysis_sessions (id) on delete cascade,
  user_id uuid not null references auth.users (id) on delete cascade,
  layer_key text not null check (
    layer_key in (
      'l1_metadata',
      'l2_visual',
      'l3_physics',
      'l4_provenance',
      'l5_audio',
      'l6_scoring'
    )
  ),
  title text not null,
  detail text not null,
  severity text not null check (severity in ('low', 'medium', 'high')),
  signal text not null check (signal in ('supports_authenticity', 'supports_suspicion', 'neutral')),
  metric_value numeric(8, 4),
  created_at timestamptz not null default timezone('utc', now())
);

create table if not exists public.contradiction_items (
  id uuid primary key default gen_random_uuid(),
  session_id uuid not null references public.analysis_sessions (id) on delete cascade,
  user_id uuid not null references auth.users (id) on delete cascade,
  title text not null,
  detail text not null,
  severity text not null check (severity in ('low', 'medium', 'high')),
  impacted_layers text[] not null default '{}',
  created_at timestamptz not null default timezone('utc', now())
);

create table if not exists public.processing_jobs (
  id uuid primary key default gen_random_uuid(),
  session_id uuid not null references public.analysis_sessions (id) on delete cascade,
  user_id uuid not null references auth.users (id) on delete cascade,
  stage text not null,
  status text not null check (status in ('queued', 'running', 'completed', 'warning', 'failed')),
  message text not null,
  progress_percent integer not null default 0 check (progress_percent >= 0 and progress_percent <= 100),
  metadata jsonb not null default '{}'::jsonb,
  started_at timestamptz,
  completed_at timestamptz,
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now())
);

create table if not exists public.audit_logs (
  id uuid primary key default gen_random_uuid(),
  user_id uuid references auth.users (id) on delete set null,
  session_id uuid references public.analysis_sessions (id) on delete set null,
  event_type text not null,
  actor text not null default 'system',
  payload jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default timezone('utc', now())
);

create index if not exists idx_media_assets_user_id on public.media_assets (user_id);
create index if not exists idx_analysis_sessions_user_id on public.analysis_sessions (user_id, created_at desc);
create index if not exists idx_analysis_sessions_media_asset_id on public.analysis_sessions (media_asset_id);
create index if not exists idx_layer_results_session_id on public.layer_results (session_id, layer_key);
create index if not exists idx_evidence_items_session_id on public.evidence_items (session_id, layer_key);
create index if not exists idx_contradiction_items_session_id on public.contradiction_items (session_id);
create index if not exists idx_processing_jobs_session_id on public.processing_jobs (session_id, created_at);
create index if not exists idx_audit_logs_session_id on public.audit_logs (session_id, created_at);

drop trigger if exists set_profiles_updated_at on public.profiles;
create trigger set_profiles_updated_at
  before update on public.profiles
  for each row execute procedure public.set_updated_at();

drop trigger if exists set_media_assets_updated_at on public.media_assets;
create trigger set_media_assets_updated_at
  before update on public.media_assets
  for each row execute procedure public.set_updated_at();

drop trigger if exists set_analysis_sessions_updated_at on public.analysis_sessions;
create trigger set_analysis_sessions_updated_at
  before update on public.analysis_sessions
  for each row execute procedure public.set_updated_at();

drop trigger if exists set_layer_results_updated_at on public.layer_results;
create trigger set_layer_results_updated_at
  before update on public.layer_results
  for each row execute procedure public.set_updated_at();

drop trigger if exists set_processing_jobs_updated_at on public.processing_jobs;
create trigger set_processing_jobs_updated_at
  before update on public.processing_jobs
  for each row execute procedure public.set_updated_at();

alter table public.profiles enable row level security;
alter table public.media_assets enable row level security;
alter table public.analysis_sessions enable row level security;
alter table public.layer_results enable row level security;
alter table public.evidence_items enable row level security;
alter table public.contradiction_items enable row level security;
alter table public.processing_jobs enable row level security;
alter table public.audit_logs enable row level security;

drop policy if exists "profiles_select_own" on public.profiles;
create policy "profiles_select_own" on public.profiles
  for select using (auth.uid() = id);

drop policy if exists "profiles_update_own" on public.profiles;
create policy "profiles_update_own" on public.profiles
  for update using (auth.uid() = id);

drop policy if exists "profiles_insert_own" on public.profiles;
create policy "profiles_insert_own" on public.profiles
  for insert with check (auth.uid() = id);

drop policy if exists "media_assets_own_all" on public.media_assets;
create policy "media_assets_own_all" on public.media_assets
  for all using (auth.uid() = user_id) with check (auth.uid() = user_id);

drop policy if exists "analysis_sessions_own_all" on public.analysis_sessions;
create policy "analysis_sessions_own_all" on public.analysis_sessions
  for all using (auth.uid() = user_id) with check (auth.uid() = user_id);

drop policy if exists "layer_results_own_all" on public.layer_results;
create policy "layer_results_own_all" on public.layer_results
  for all using (auth.uid() = user_id) with check (auth.uid() = user_id);

drop policy if exists "evidence_items_own_all" on public.evidence_items;
create policy "evidence_items_own_all" on public.evidence_items
  for all using (auth.uid() = user_id) with check (auth.uid() = user_id);

drop policy if exists "contradiction_items_own_all" on public.contradiction_items;
create policy "contradiction_items_own_all" on public.contradiction_items
  for all using (auth.uid() = user_id) with check (auth.uid() = user_id);

drop policy if exists "processing_jobs_own_all" on public.processing_jobs;
create policy "processing_jobs_own_all" on public.processing_jobs
  for all using (auth.uid() = user_id) with check (auth.uid() = user_id);

drop policy if exists "audit_logs_own_all" on public.audit_logs;
create policy "audit_logs_own_all" on public.audit_logs
  for all using (auth.uid() = user_id) with check (auth.uid() = user_id);

insert into storage.buckets (id, name, public)
values ('media-uploads', 'media-uploads', false)
on conflict (id) do nothing;

drop policy if exists "storage_media_uploads_read_own" on storage.objects;
create policy "storage_media_uploads_read_own" on storage.objects
  for select using (
    bucket_id = 'media-uploads'
    and auth.uid() is not null
    and (storage.foldername(name))[1] = auth.uid()::text
  );

drop policy if exists "storage_media_uploads_write_own" on storage.objects;
create policy "storage_media_uploads_write_own" on storage.objects
  for insert with check (
    bucket_id = 'media-uploads'
    and auth.uid() is not null
    and (storage.foldername(name))[1] = auth.uid()::text
  );

drop policy if exists "storage_media_uploads_update_own" on storage.objects;
create policy "storage_media_uploads_update_own" on storage.objects
  for update using (
    bucket_id = 'media-uploads'
    and auth.uid() is not null
    and (storage.foldername(name))[1] = auth.uid()::text
  );

drop policy if exists "storage_media_uploads_delete_own" on storage.objects;
create policy "storage_media_uploads_delete_own" on storage.objects
  for delete using (
    bucket_id = 'media-uploads'
    and auth.uid() is not null
    and (storage.foldername(name))[1] = auth.uid()::text
  );
