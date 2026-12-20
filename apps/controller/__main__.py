"""Offline startup check. This module never starts a service."""
import argparse
import sys

from packages.security.config import ConfigurationError, load_config

def main() -> int:
    parser = argparse.ArgumentParser(description="Local AI Companion controller (offline bootstrap)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--validate-config", metavar="PATH", help="validate settings without credentials or services")
    mode.add_argument("--check", action="store_true", help="check that the entry point imports")
    args = parser.parse_args()
    if args.validate_config is not None:
        try:
            load_config(args.validate_config)
        except ConfigurationError as error:
            print(f"controller: {error}", file=sys.stderr)
            return 1
        print("controller: settings valid; no service started")
    elif args.check:
        print("controller: offline bootstrap ready; no service started")
    else:
        parser.print_help()
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
