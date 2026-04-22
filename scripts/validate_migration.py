from __future__ import annotations

import json
import re
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
MIGRATION = REPO_ROOT / "supabase" / "migrations" / "20260421221500_init_forensic_trust.sql"


def assert_contains(pattern: str, text: str, description: str) -> None:
    if not re.search(pattern, text, re.IGNORECASE | re.MULTILINE):
        raise AssertionError(f"Missing expected migration fragment: {description}")


def main() -> None:
    sql = MIGRATION.read_text(encoding="utf-8")

    required_tables = [
        "profiles",
        "media_assets",
        "analysis_sessions",
        "layer_results",
        "evidence_items",
        "contradiction_items",
        "processing_jobs",
        "audit_logs",
    ]
    for table in required_tables:
        assert_contains(
            rf"create table if not exists public\.{table}\b",
            sql,
            f"table {table}",
        )
        assert_contains(
            rf"alter table public\.{table}\s+enable row level security",
            sql,
            f"RLS enable on {table}",
        )

    required_policies = [
        "profiles_select_own",
        "profiles_update_own",
        "profiles_insert_own",
        "media_assets_own_all",
        "analysis_sessions_own_all",
        "layer_results_own_all",
        "evidence_items_own_all",
        "contradiction_items_own_all",
        "processing_jobs_own_all",
        "audit_logs_own_all",
    ]
    for policy in required_policies:
        assert_contains(rf'create policy "{policy}"', sql, f"policy {policy}")

    required_storage_policies = [
        "storage_media_uploads_read_own",
        "storage_media_uploads_write_own",
        "storage_media_uploads_update_own",
        "storage_media_uploads_delete_own",
    ]
    for policy in required_storage_policies:
        assert_contains(rf'create policy "{policy}"', sql, f"storage policy {policy}")

    assert_contains(
        r"insert into storage\.buckets \(id, name, public\)\s+values \('media-uploads', 'media-uploads', false\)",
        sql,
        "media-uploads bucket insert",
    )
    assert_contains(
        r"unique \(session_id, layer_key\)",
        sql,
        "layer_results unique constraint",
    )
    assert_contains(
        r"create or replace function public\.handle_new_user\(\)",
        sql,
        "handle_new_user trigger function",
    )
    assert_contains(
        r"create trigger on_auth_user_created",
        sql,
        "auth user created trigger",
    )

    report = {
        "migration": str(MIGRATION),
        "table_count_verified": len(required_tables),
        "policy_count_verified": len(required_policies) + len(required_storage_policies),
        "storage_bucket_verified": "media-uploads",
        "status": "ok",
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
