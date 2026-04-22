# Forensic Trust API

FastAPI service for the forensic trust engine MVP.

## Local Run

```bash
python3 -m pip install -e ".[dev]"
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

## Test

```bash
python3 -m pytest
python3 -m ruff check app tests
```

## Auth Model

- Production flow: Supabase bearer token sent in `Authorization: Bearer ...`
- Local/tests: `API_ALLOW_DEV_AUTH_BYPASS=true` plus `x-dev-user-id` header

## Storage Model

- Production flow: files stored in Supabase bucket `media-uploads`
- Local smoke tests: `storage_bucket=local` and `storage_path=/absolute/path/to/file`
