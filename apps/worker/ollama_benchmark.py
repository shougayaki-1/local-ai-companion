"""Report local health or benchmark a fixed synthetic prompt without logging it."""

import argparse
from collections.abc import Sequence
import json
import statistics
import sys

from .ollama import OllamaClient, OllamaError


_SYNTHETIC_PROMPT = "短く一言で: 7かける8はいくつですか？"


def measure(client: OllamaClient, roles: dict[str, str], repeat: int) -> dict:
    if type(repeat) is not int or not 1 <= repeat <= 5:
        raise ValueError("repeat must be between 1 and 5")
    results = {}
    for role, model in roles.items():
        samples = [client.generate(model, _SYNTHETIC_PROMPT) for _ in range(repeat)]
        speed = [s.tokens_per_second for s in samples if s.tokens_per_second is not None]
        results[role] = {
            "samples": len(samples),
            "median_elapsed_ms": round(statistics.median(s.elapsed_ms for s in samples), 1),
            "median_tokens_per_second": round(statistics.median(speed), 1) if speed else None,
            "load_ms_by_sample": [
                round(s.load_ms, 1) if s.load_ms is not None else None for s in samples
            ],
        }
    return {"mode": "single" if len(roles) == 1 else "role_split", "results": results}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", choices=("127.0.0.1", "::1"), default="127.0.0.1")
    parser.add_argument("--port", type=int, default=11434)
    parser.add_argument("--timeout", type=float, default=20.0)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("health")
    benchmark = sub.add_parser("benchmark")
    benchmark.add_argument("--model", required=True, help="name of an already installed model")
    benchmark.add_argument("--decision-model", help="optional second model for role split")
    benchmark.add_argument("--repeat", type=int, choices=range(1, 6), default=1)
    args = parser.parse_args(argv)
    try:
        client = OllamaClient(args.host, args.port, args.timeout)
        if args.command == "health":
            report = {"status": "ok", "version": client.version()}
        else:
            roles = {"reply": args.model}
            if args.decision_model:
                roles["decision"] = args.decision_model
            report = measure(client, roles, args.repeat)
    except (OllamaError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
