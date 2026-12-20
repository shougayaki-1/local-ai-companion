"""Render and recognize a fixed Japanese fixture, ask local Muse, render its reply."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from apps.worker.ollama import OllamaClient

PROMPT = "七かける八はいくつですか。数字だけで答えてください。"


def run(*args: str) -> str:
    return subprocess.run(args, check=True, capture_output=True, text=True, timeout=40).stdout.strip()


def render(text: str, output: Path) -> float:
    run("/usr/bin/say", "-v", "Kyoko", "-o", str(output), text)
    duration = float(run("/usr/bin/afinfo", str(output)).split("estimated duration: ")[1].split()[0])
    if duration <= 0:
        raise RuntimeError("empty synthetic audio")
    return duration


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output-parent", type=Path, default=None, help="Existing directory for a new private temporary result directory")
    args = p.parse_args()
    if sys.platform != "darwin":
        p.error("macOS only")
    root = Path(tempfile.mkdtemp(prefix="companion-audio-smoke.", dir=args.output_parent))
    input_file, reply_file = root / "prompt.aiff", root / "reply.aiff"
    input_seconds = render(PROMPT, input_file)
    t = time.monotonic()
    transcript = run("/usr/bin/swift", str(Path(__file__).with_name("macos_local_asr.swift")), str(input_file))
    asr_seconds = time.monotonic() - t
    if not re.search(r"(?:7|七)\s*(?:[×x*]|かける)\s*(?:8|八)", transcript):
        raise RuntimeError("synthetic math prompt did not survive ASR")
    t = time.monotonic()
    reply = OllamaClient().generate("muse-glimmer-1.5:latest", transcript).text.strip()
    muse_seconds = time.monotonic() - t
    if reply != "56":
        raise RuntimeError("unexpected Muse answer")
    reply_seconds = render(reply, reply_file)
    print(json.dumps(dict(directory=str(root), transcript=transcript, answer=reply,
                          input_seconds=input_seconds, asr_seconds=round(asr_seconds, 3),
                          muse_seconds=round(muse_seconds, 3), reply_seconds=reply_seconds),
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
