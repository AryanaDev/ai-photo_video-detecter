# Forensic Trust Engine MVP

Production-oriented MVP for media authenticity analysis with:

- `apps/mobile`: Expo React Native client for sign-in, upload, polling, history, and detail views
- `apps/api`: FastAPI service that orchestrates layered forensic analysis and stores partial results
- `packages/shared-types`: TypeScript contracts used by the mobile app
- `packages/scoring`: scoring weights/config shared with the backend
- `packages/ui`: minimal React Native UI primitives
- `supabase`: SQL migration and policy definitions
- `fixtures`: real image, video, and audio fixtures used by tests and manual runs

## What It Does

The system accepts an image or video, stores it in Supabase Storage, creates an analysis session, then evaluates the media across these layers:

1. `L1 Metadata / Provenance`: EXIF, container details, timestamps, edit-software hints
2. `L2 Visual AI Artifact Detection`: repeated texture, smoothing, edge inconsistency, flicker hooks
3. `L3 Camera Physics / Screen Reality`: moire, pixel-grid periodicity, compression boundaries, brightness pulse
4. `L4 Cryptographic Provenance`: C2PA interface with graceful fallback
5. `L5 Audio / Timeline Continuity`: extraction, silence/splice/room-tone heuristics, placeholders for voice/lip-sync
6. `L6 Final Trust Engine`: deterministic weighted scoring and contradiction penalties

The API stores partial results after each layer, so the mobile client can poll and render progress instead of waiting for a monolithic final response.

## Repo Layout

```text
apps/
  api/                 FastAPI analysis service
  mobile/              Expo app
packages/
  scoring/             Shared weight configuration
  shared-types/        TypeScript domain models
  ui/                  Minimal React Native components
supabase/
  migrations/          SQL schema + RLS + storage policies
  tests/               Manual SQL verification notes
scripts/
  bootstrap.sh         Install JS + Python dependencies
  dev_up.sh            Near one-click local backend + Expo runner
  dev_status.sh        Check local iPhone-testing readiness
  run-api.sh           Start FastAPI locally
  run-mobile.sh        Start Expo locally
  test.sh              Run API tests + mobile typecheck
  regenerate_fixtures.py
docs/
  architecture.md
  manual-testing.md
fixtures/
  images/
  videos/
  audio/
```

## Install

Prerequisites:

- Node.js 20+ with `pnpm`
- Python 3.11+
- A Supabase project

Install everything:

```bash
./scripts/bootstrap.sh
```

Or manually:

```bash
pnpm install
cd apps/api && python3 -m pip install -e ".[dev]"
```

## Configure

1. The helper scripts can create missing `.env` files from the examples for you.
2. Fill in:
   - Supabase URL
   - Supabase anon key
   - Supabase service role key for the API
3. Apply `supabase/migrations/20260421221500_init_forensic_trust.sql`
4. Create at least one email/password user in Supabase Auth

## Local iPhone Testing

Check what is missing:

```bash
./scripts/dev_status.sh
```

`dev_status.sh` will create missing `apps/api/.env` and `apps/mobile/.env` from the example files when needed, then tell you exactly which values still need to be filled.

Near one-click backend + Expo startup:

```bash
./scripts/dev_up.sh
```

This command will:

- create missing `apps/api/.env` and `apps/mobile/.env` from the example files
- detect your LAN IP
- write `EXPO_PUBLIC_API_BASE_URL=http://YOUR-LAN-IP:8000` into `apps/mobile/.env`
- start the FastAPI backend on `0.0.0.0:8000`
- verify `/health`
- start Expo in LAN mode so you can scan the QR code from Expo Go

If Supabase credentials are still missing, the script fails clearly and tells you exactly which values to fill. For backend-only local verification without Supabase, run:

```bash
./scripts/dev_up.sh --backend-only
```

## Run

API:

```bash
./scripts/run-api.sh
```

Mobile:

```bash
./scripts/run-mobile.sh
```

## Test

Full local validation:

```bash
./scripts/test.sh
```

Or individually:

```bash
cd apps/api && python3 -m pytest
pnpm --filter @forensic-trust/mobile typecheck
```

## Notes

- `ffmpeg` is optional on the host; the API falls back to the bundled binary provided by `imageio-ffmpeg`
- `exiftool` is optional; the metadata layer falls back to Pillow EXIF parsing
- C2PA verification is implemented as a safe interface and returns `unsupported` or `not_present` instead of failing
- The UI is intentionally minimal; functionality and inspectability are prioritized over polish
