# Mac synthetic-audio smoke

On a Mac with the Kyoko voice, working on-device Japanese Speech assets,
Apple Swift tooling, and a running loopback Ollama containing
`muse-glimmer-1.5:latest`, run from the repository root:

    python3 scripts/macos_audio_smoke.py

This renders a fixed Japanese multiplication question, transcribes that file
through macOS Speech with on-device recognition required, asks the configured
local Muse model for the answer, and renders the verified answer to a second
AIFF. Nothing is played. It does not listen to a microphone, join Discord, or
download models. The command prints elapsed timings and the private temporary
directory containing the two synthetic files; delete it when no longer needed.

Unavailable Japanese Speech assets, a sandbox that blocks local speech or
loopback access, and an empty speech render are failures, not skips or cloud
fallbacks. This is an optional Mac smoke test, not a portable CI requirement
or a test of Discord voice reception.
