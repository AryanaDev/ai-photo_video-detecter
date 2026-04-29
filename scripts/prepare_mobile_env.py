from __future__ import annotations

import argparse
from pathlib import Path

from local_dev_utils import (
    detect_lan_ip,
    ensure_env_file,
    is_configured_value,
    load_env_file,
    repo_root,
    upsert_env_values,
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Ensure mobile .env exists and point it at the local backend.")
    parser.add_argument("--api-port", type=int, default=8000, help="Backend port to write into EXPO_PUBLIC_API_BASE_URL.")
    parser.add_argument("--lan-ip", default=None, help="Override the detected LAN IP.")
    args = parser.parse_args()

    root = repo_root()
    mobile_env = root / "apps" / "mobile" / ".env"
    mobile_example = root / "apps" / "mobile" / ".env.example"

    created = ensure_env_file(mobile_env, mobile_example)
    lan_ip = args.lan_ip or detect_lan_ip()
    api_base_url = f"http://{lan_ip}:{args.api_port}"
    api_env = load_env_file(root / "apps" / "api" / ".env")
    backend_supabase_ready = (
        is_configured_value(api_env.get("SUPABASE_URL"))
        and is_configured_value(api_env.get("SUPABASE_ANON_KEY"))
        and is_configured_value(api_env.get("SUPABASE_SERVICE_ROLE_KEY"))
    )
    upsert_env_values(
        mobile_env,
        {
            "EXPO_PUBLIC_API_BASE_URL": api_base_url,
            "EXPO_PUBLIC_LOCAL_DEV_MODE": "false" if backend_supabase_ready else "true",
            "EXPO_PUBLIC_LOCAL_DEV_USER_ID": "iphone12-tester",
        },
    )

    action = "created and updated" if created else "updated"
    print(f"{mobile_env} {action}")
    print(f"EXPO_PUBLIC_API_BASE_URL={api_base_url}")
    print(
        "EXPO_PUBLIC_LOCAL_DEV_MODE="
        + ("false" if backend_supabase_ready else "true")
    )


if __name__ == "__main__":
    main()
