from __future__ import annotations

import argparse
import json

from local_dev_utils import detect_lan_ip


def main() -> None:
    parser = argparse.ArgumentParser(description="Detect the best-effort LAN IP for local phone testing.")
    parser.add_argument("--json", action="store_true", help="Emit JSON instead of plain text.")
    args = parser.parse_args()

    ip_address = detect_lan_ip()
    if args.json:
        print(json.dumps({"lan_ip": ip_address}, indent=2))
        return
    print(ip_address)


if __name__ == "__main__":
    main()
