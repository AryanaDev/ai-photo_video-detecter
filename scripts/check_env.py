from __future__ import annotations

import argparse
import json
import shutil
import sys
from urllib import error, request
from pathlib import Path

from local_dev_utils import (
    detect_lan_ip,
    ensure_env_file,
    is_configured_value,
    load_env_file,
    repo_root,
)


def _print(message: str, quiet: bool) -> None:
    if not quiet:
        print(message)


def _is_truthy(value: str | None) -> bool:
    return value is not None and value.strip().lower() in {"1", "true", "yes", "on"}


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate local testing env for backend + Expo + iPhone.")
    parser.add_argument(
        "--mode",
        choices=("status", "backend", "phone"),
        default="status",
        help="Validation strictness. 'status' never fails, 'backend' requires backend-ready, 'phone' requires iPhone upload readiness.",
    )
    parser.add_argument("--write-missing", action="store_true", help="Create .env files from .env.example when absent.")
    parser.add_argument("--api-port", type=int, default=8000, help="Backend port used for health and mobile API URL checks.")
    parser.add_argument("--check-backend", action="store_true", help="Attempt to reach the backend health endpoint.")
    parser.add_argument("--json", action="store_true", help="Emit JSON instead of human-readable output.")
    parser.add_argument("--quiet", action="store_true", help="Suppress human-readable output.")
    args = parser.parse_args()

    root = repo_root()
    api_env_path = root / "apps" / "api" / ".env"
    mobile_env_path = root / "apps" / "mobile" / ".env"
    api_example = root / "apps" / "api" / ".env.example"
    mobile_example = root / "apps" / "mobile" / ".env.example"

    created_files: list[str] = []
    if args.write_missing:
        if ensure_env_file(api_env_path, api_example):
            created_files.append(str(api_env_path))
        if ensure_env_file(mobile_env_path, mobile_example):
            created_files.append(str(mobile_env_path))

    api_env = load_env_file(api_env_path)
    mobile_env = load_env_file(mobile_env_path)
    lan_ip = detect_lan_ip()
    expected_mobile_api_base_url = f"http://{lan_ip}:{args.api_port}"

    fixtures = {
        "camera_like_image": (root / "fixtures" / "images" / "camera_like.jpg").exists(),
        "screen_replay_image": (root / "fixtures" / "images" / "grid_replay.jpg").exists(),
        "demo_video": (root / "fixtures" / "videos" / "demo_clip.mp4").exists(),
        "room_tone_audio": (root / "fixtures" / "audio" / "room_tone.wav").exists(),
    }
    fixtures_ready = all(fixtures.values())

    api_supabase_url = api_env.get("SUPABASE_URL")
    api_supabase_anon = api_env.get("SUPABASE_ANON_KEY")
    api_supabase_service_role = api_env.get("SUPABASE_SERVICE_ROLE_KEY")
    mobile_supabase_url = mobile_env.get("EXPO_PUBLIC_SUPABASE_URL")
    mobile_supabase_anon = mobile_env.get("EXPO_PUBLIC_SUPABASE_ANON_KEY")
    mobile_api_base_url = mobile_env.get("EXPO_PUBLIC_API_BASE_URL")
    mobile_local_dev_mode = _is_truthy(mobile_env.get("EXPO_PUBLIC_LOCAL_DEV_MODE"))

    backend_supabase_ready = (
        is_configured_value(api_supabase_url)
        and is_configured_value(api_supabase_anon)
        and is_configured_value(api_supabase_service_role)
    )
    mobile_supabase_ready = is_configured_value(mobile_supabase_url) and is_configured_value(
        mobile_supabase_anon
    )
    mobile_api_url_ready = mobile_api_base_url == expected_mobile_api_base_url

    backend_mode = "supabase" if backend_supabase_ready else "in-memory"
    mobile_mode = "local-dev" if mobile_local_dev_mode else "supabase"
    backend_ready = fixtures_ready
    phone_ready = (
        fixtures_ready
        and (
            mobile_local_dev_mode
            or (
                backend_supabase_ready
                and mobile_supabase_ready
                and (
                    mobile_supabase_url is None
                    or api_supabase_url is None
                    or mobile_supabase_url == api_supabase_url
                )
            )
        )
    )

    backend_health: dict[str, str | bool] = {
        "checked": False,
        "ok": False,
        "url": f"http://127.0.0.1:{args.api_port}/health",
        "detail": "not checked",
    }
    if args.check_backend:
        backend_health["checked"] = True
        try:
            with request.urlopen(str(backend_health["url"]), timeout=2.0) as response:
                body = response.read().decode("utf-8", errors="replace")
                backend_health["ok"] = response.status == 200
                backend_health["detail"] = body
        except error.URLError as exc:
            backend_health["detail"] = str(exc)
        except Exception as exc:  # noqa: BLE001
            backend_health["detail"] = str(exc)

    missing_for_phone: list[str] = []
    if not mobile_local_dev_mode and not mobile_supabase_ready:
        missing_for_phone.append(
            "Fill EXPO_PUBLIC_SUPABASE_URL and EXPO_PUBLIC_SUPABASE_ANON_KEY in apps/mobile/.env."
        )
    if not mobile_local_dev_mode and not backend_supabase_ready:
        missing_for_phone.append(
            "Fill SUPABASE_URL, SUPABASE_ANON_KEY, and SUPABASE_SERVICE_ROLE_KEY in apps/api/.env."
        )
    if (
        not mobile_local_dev_mode
        and
        is_configured_value(mobile_supabase_url)
        and is_configured_value(api_supabase_url)
        and mobile_supabase_url != api_supabase_url
    ):
        missing_for_phone.append(
            "Use the same Supabase project URL in apps/mobile/.env and apps/api/.env."
        )
    if not fixtures_ready:
        missing_for_phone.append("Restore the sample fixtures under fixtures/images, fixtures/videos, and fixtures/audio.")

    prerequisites = {
        "python3": shutil.which("python3") is not None,
        "pnpm": shutil.which("pnpm") is not None,
        "curl": shutil.which("curl") is not None,
    }

    report = {
        "created_files": created_files,
        "lan_ip": lan_ip,
        "expected_mobile_api_base_url": expected_mobile_api_base_url,
        "api_env_path": str(api_env_path),
        "mobile_env_path": str(mobile_env_path),
        "backend": {
            "mode_if_started_now": backend_mode,
            "fixtures_ready": fixtures_ready,
            "supabase_ready": backend_supabase_ready,
            "ready": backend_ready,
        },
        "mobile": {
            "mode": mobile_mode,
            "local_dev_mode": mobile_local_dev_mode,
            "supabase_ready": mobile_supabase_ready,
            "api_base_url": mobile_api_base_url,
            "api_base_url_matches_detected_lan": mobile_api_url_ready,
        },
        "backend_health": backend_health,
        "prerequisites": prerequisites,
        "fixtures": fixtures,
        "phone_testing_ready": phone_ready,
        "missing_for_phone": missing_for_phone,
    }

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        _print("Local Test Status", args.quiet)
        if created_files:
            for created in created_files:
                _print(f"- Created {created} from its example file.", args.quiet)
        _print(f"- Detected LAN IP: {lan_ip}", args.quiet)
        _print(f"- Expected mobile API base URL: {expected_mobile_api_base_url}", args.quiet)
        _print(f"- Backend mode if started now: {backend_mode}", args.quiet)
        _print(f"- Mobile mode if started now: {mobile_mode}", args.quiet)
        _print(f"- Backend ready: {'yes' if backend_ready else 'no'}", args.quiet)
        _print(f"- Phone testing ready: {'yes' if phone_ready else 'no'}", args.quiet)
        if args.check_backend:
            _print(
                f"- Backend health check: {'ok' if backend_health['ok'] else 'not reachable'} at {backend_health['url']}",
                args.quiet,
            )
        if not mobile_api_url_ready:
            _print(
                "- Mobile API URL will be set automatically by scripts/prepare_mobile_env.py or scripts/dev_up.sh.",
                args.quiet,
            )
        if missing_for_phone:
            _print("Missing for full iPhone upload testing:", args.quiet)
            for item in missing_for_phone:
                _print(f"  - {item}", args.quiet)
        elif mobile_local_dev_mode:
            _print("- Local dev mode is enabled: iPhone testing will use direct backend upload.", args.quiet)
        else:
            _print("- Mobile and backend Supabase configuration look ready for iPhone testing.", args.quiet)

    if args.mode == "backend" and not backend_ready:
        sys.exit(1)
    if args.mode == "phone" and not phone_ready:
        sys.exit(1)


if __name__ == "__main__":
    main()
