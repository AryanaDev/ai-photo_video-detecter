alter table public.media_assets
  add column if not exists preview_storage_path text,
  add column if not exists extension text;

alter table public.analysis_sessions
  add column if not exists model_version text not null default 'forensics-v3',
  add column if not exists report_json jsonb;

alter table public.analysis_sessions
  drop constraint if exists analysis_sessions_verdict_label_check;

alter table public.analysis_sessions
  add constraint analysis_sessions_verdict_label_check check (
    verdict_label is null
    or verdict_label in (
      'likely_real',
      'likely_ai',
      'manipulated',
      'replayed_screen',
      'suspicious',
      'inconclusive',
      'real_camera_capture',
      'ai_generated',
      'replayed_from_screen'
    )
  );

create unique index if not exists idx_media_assets_user_sha256_unique
  on public.media_assets (user_id, sha256)
  where sha256 is not null;

create unique index if not exists idx_analysis_sessions_media_asset_model_version_unique
  on public.analysis_sessions (media_asset_id, model_version);
