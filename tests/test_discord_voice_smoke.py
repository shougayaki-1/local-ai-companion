from contextlib import redirect_stderr
import io
import unittest

from apps.controller.discord_preflight import TestTarget
from apps.controller.discord_voice_smoke import SmokeError, VoiceState, main, run_smoke

TARGET = TestTarget("100", "200", "300", "voice")


class Fake:
    def __init__(self, state=VoiceState(None), *, fail_join=False, fail_leave=False):
        self.voice = state
        self.events = []
        self.fail_join, self.fail_leave = fail_join, fail_leave

    async def open(self):
        self.events.append("open")

    def state(self):
        return self.voice

    async def join_silent(self):
        self.events.append("join")
        self.voice = VoiceState(TARGET.channel_id, True, True)
        if self.fail_join:
            raise SmokeError("simulated_join_failure")

    async def leave(self):
        self.events.append("leave")
        if self.fail_leave:
            raise SmokeError("simulated_leave_failure")
        self.voice = VoiceState(None)

    async def close(self):
        self.events.append("close")


class VoiceSmokeTest(unittest.IsolatedAsyncioTestCase):
    async def test_joins_silently_once_and_leaves(self):
        adapter = Fake()
        await run_smoke(adapter, TARGET)
        self.assertEqual(adapter.events, ["open", "join", "leave", "close"])
        self.assertIsNone(adapter.voice.channel_id)

    async def test_refuses_when_already_in_voice(self):
        adapter = Fake(VoiceState("400"))
        with self.assertRaisesRegex(SmokeError, "bot_already_in_voice"):
            await run_smoke(adapter, TARGET)
        self.assertEqual(adapter.events, ["open", "close"])

    async def test_cleans_up_even_on_failed_handshake(self):
        adapter = Fake(fail_join=True)
        with self.assertRaisesRegex(SmokeError, "simulated_join_failure"):
            await run_smoke(adapter, TARGET)
        self.assertEqual(adapter.events, ["open", "join", "leave", "close"])

    async def test_leave_failure_is_not_success(self):
        adapter = Fake(fail_leave=True)
        with self.assertRaisesRegex(SmokeError, "voice_leave_unverified"):
            await run_smoke(adapter, TARGET)
        self.assertEqual(adapter.events, ["open", "join", "leave", "close"])


class ExplicitOptInTest(unittest.TestCase):
    def test_no_transport_or_credential_without_confirmation(self):
        with redirect_stderr(io.StringIO()) as stderr:
            result = main(
                ["--bot-id", "100", "--guild-id", "200", "--channel-id", "300"],
                variables={},
                adapter_factory=lambda *_: self.fail("must not create a transport"),
            )
        self.assertEqual(result, 2)
        self.assertIn("private_voice_confirmation_required", stderr.getvalue())
