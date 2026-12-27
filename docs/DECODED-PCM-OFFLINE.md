# Decoded PCM → ASR → Muse → existing text/TTS contract (#2, #13, #27)

This is a controller-side **offline** slice, stacked on the existing #58 Muse
transport (commit `721ffe3b9b6f2fb435dd37adaa0c51c1093ef951`). It does not replace
#61/#62's silent dedicated-VC join/leave, #66's Mac synthetic file ASR/Muse/TTS,
#67–71's desktop synthetic workflows, or #47's ASR benchmark.

## Run without a microphone, Discord, model, or new package

From the repository root using Python 3.12 (the CI target):

```sh
python -m apps.controller.decoded_pcm_smoke
python -m unittest discover -s tests -p test_decoded_voice_conversation.py -v
```

The module enters a local synthetic session, consents as a synthetic speaker,
feeds three 20 ms PCM frames and confirms the turn's end. It exercises the
actual stereo→mono conversion and WAV framing, calls an injected ASR stub,
passes the transcript through the same bounded local OllamaClient protocol
(#58 `think:false`) using an injected **fake transport**, validates Muse's
short JSON decision, and sends exactly one sanitized TextPost to a fake TTS
sink. A second poll of the same addressed turn does not retry.

The JSON receipt includes only counters and a **simulated** clock: input end,
ASR final, Muse start, reply final stub, and first TTS output stub. These
numbers are fixed fixture offsets, not measured reaction/ASR/LLM/TTS latency.
No actual model inference, voice output, audio file, network or Discord
operation occurs. Failures are test failures, not automatic fallback/retry.

## Integration boundary

* `DecodedVoiceConversation` uses the existing approved command interface, a
  separate VoiceIngress before buffering, and the existing OfflineConversation
  consent/capture gate before forwarding each complete WAV to the injected ASR.
  The same controller execution context owns both; this bridge is synchronous.
* A future adapter must establish a current SSRC→participant mapping from
  verified membership/voice-state metadata, confirm non-bot status, derive
  consent from that speaker's own authenticated action, and issue a permit
  before passing any audio. Every decoder frame must carry the matching current
  guild session/channel, speaker, human status, and monotonic capture time.
  Do not interpret speech, PCM or transcripts as commands or identities.
* Only 48 kHz signed little-endian stereo PCM16 (960 stereo pairs/20 ms), one
  bound speaker per capture, is accepted. Convert to 48 kHz mono PCM16, then
  assemble active frames into memory-only WAV. This simple energy gate is not
  Whisper VAD or human/noise classification; tones/noise can activate it and
  downmix can cancel opposing stereo channels. Three active windows minimum;
  flush after ten quiet windows or a **verified speech end**. Invalid, gapped,
  duplicate/non-monotonic or over-eight-second turns are discarded, not
  truncated/reassembled. A new capture invalidates the old handle immediately,
  including an already-running synchronous ASR read, even before any new PCM.
  Outstanding conversation decisions are cancelled on replacement; a different
  speaker's still-current ASR handle is not invalidated by that replacement.
  Maximum concurrent captures 8, positive consents 32; raw mono accumulation capped at
  8 × 8 seconds (roughly 6 MiB); transient conversion copies are extra.
* Disconnect/remapping/unknown decoder state never flushes buffered sound.
  Call `discard_capture` and, when participant identity/membership is lost,
  `set_speech_consent(..., False)` so short-term memory is revoked. Pause,
  leave, consent withdrawal and topic change clear current assembly. An ASR
  or Muse callback already running cannot be cancelled by this synchronous
  slice; the existing revision/pending ticket guards discard stale results.
  This is not a promise of OS-level secure memory erasure or worker cancellation.
* The Muse adapter supplies only the three latest bounded transcript texts,
  without speaker IDs, as untrusted JSON data to the fixed local model. It
  expects exact `should_speak` and `message` keys; malformed, ambiguous or
  empty decisions stay silent. Full persona/structured conversation fields
  and independently authenticated worker orchestration remain separate work.
* A newly active utterance immediately invalidates an in-flight decision even
  before its ASR result exists. Addressed decisions are attempted at most once
  per accepted ASR turn; unclear replies or delivery are not auto-retried. The
  existing text serializer enforces a single-line ≤100 character reply with
  no mentions. The supplied sink must remain a synthetic local double here;
  delivery defaults disabled. The inherited TextPost channel ID is currently
  the synthetic voice-channel placeholder, NOT an authorized Discord text
  channel. A live adapter must resolve a distinct trusted output-channel
  mapping, recheck membership/permissions and explicit disclosure consent,
  and never post using the voice ID by default. No real TTS/playback, send, or
  playback feedback isolation is implemented. The existing reading bot remains the initial TTS
  path; native TTS is not enabled by this module.

## Live blockers and acceptance still needed

At this stage #61/#62 names `discord.py` 2.7.1 + `davey` 0.1.6 for silent
join, **not** receive or a proven DAVE-compatible decoder. The tested local
Python interpreter had no discord.py, davey or receive extension installed.
No audio receiver/decoder was selected or installed as part of this change.
A separate isolated PoC must pin/verify the actual compatible Discord DAVE/Opus
receive path, authoritative speaker identity, speaking-end/gap behavior and
single-controller event-queue backpressure. Do not connect a default receiver
or turn real audio into the synthetic fixture. Native ASR adapters must also
prove bounded, memory-only handling, cancellation and language recognition;
#66's synthetic file trial does not approve real audio processing.

Before live testing obtain separate participant consent and private approved
voice/text-channel scope. Verify real ASR/Muse/TTS stage latency, revocation and
late responses, bot echo suppression, no unauthorized recording or post,
Discord TTS compatibility, multiple speakers, and failure recovery. Issue #2,
#13, #25 and #27 are still partial/unverified, not closed by this slice.
