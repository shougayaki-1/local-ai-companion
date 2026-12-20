"""Offline startup check. This module never starts a service."""
import argparse

def main() -> int:
    parser = argparse.ArgumentParser(description="Local AI Companion controller (offline bootstrap)")
    parser.add_argument("--check", action="store_true", help="check that the entry point imports")
    args = parser.parse_args()
    if args.check:
        print("controller: offline bootstrap ready; no service started")
    else:
        parser.print_help()
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
