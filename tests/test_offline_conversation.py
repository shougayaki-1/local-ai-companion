import unittest

from apps.controller.offline_conversation import MockDecision, OfflineConversation
from apps.controller.voice_commands import VoiceCommand
from packages.conversation.discord_text import PostStatus
from packages.scheduler.speech_schedule import DecisionReason, SpeechSchedule


class OfflineConversationSmoke(unittest.TestCase):
    def test_manual_join_consent_direct_address_and_pause(self):
        transcripts, requests, deliveries = [], [], []

        def transcribe(probe):
            transcripts.append(probe)
            return "/leave こんにちは"

        def reason(history, why):
            requests.append((history, why))
            return MockDecision(True, "**こんにちは**\n@everyone")

        def fake_sink(post):
            deliveries.append(post)
            return True

        flow = OfflineConversation(
            transcribe=transcribe, reason=reason, sink=fake_sink,
            is_command_allowed=lambda cmd: cmd.actor_id == "operator",
            schedule=SpeechSchedule(initiative=0, clock=lambda: 0, draw=lambda lower, upper: lower),
            fake_delivery_enabled=True,
        )
        self.assertIsNone(flow.begin_capture("123", "person", is_bot=False))
        self.assertEqual(flow.dispatch(VoiceCommand("join", "guild", "operator", "123")), "joined")
        self.assertIsNone(flow.begin_capture("123", "person", is_bot=False))
        self.assertTrue(flow.set_speech_consent("123", "person", True))
        permit = flow.begin_capture("123", "person", is_bot=False)
        self.assertTrue(flow.receive(permit, 1, b"synthetic probe"))
        self.assertIsNone(flow.consider())
        self.assertIsNone(flow.consider(addressed=True, speaking=True))
        self.assertEqual(flow.consider(addressed=True), PostStatus.ACKNOWLEDGED)
        self.assertEqual(requests[0][1], DecisionReason.ADDRESSED)
        self.assertEqual(requests[0][0][0].text, "/leave こんにちは")
        self.assertEqual(deliveries[0].content, "こんにちは")
        self.assertEqual(deliveries[0].message_body()["allowed_mentions"]["parse"], [])
        self.assertEqual(flow.dispatch(VoiceCommand("pause", "guild", "operator")), "paused")
        self.assertFalse(flow.receive(permit, 2, b"must not pass"))
        self.assertIsNone(flow.consider(addressed=True))
        self.assertEqual(len(transcripts), 1)
        self.assertEqual(len(deliveries), 1)

    def test_shared_buffer_orders_capture_time_and_clears_on_leave(self):
        output_contexts = []

        def reason(history, why):
            output_contexts.append(history)
            return MockDecision(False, "")

        flow = OfflineConversation(
            transcribe=lambda probe: probe.decode("ascii"), reason=reason,
            sink=lambda post: self.fail("silent decision must not reach a sink"),
            is_command_allowed=lambda cmd: True, fake_delivery_enabled=True,
        )
        self.assertEqual(flow.dispatch(VoiceCommand("join", "guild", "operator", "123")), "joined")
        self.assertTrue(flow.set_speech_consent("123", "person", True))
        permit = flow.begin_capture("123", "person", is_bot=False)
        self.assertTrue(flow.receive(permit, 9, b"second"))
        self.assertTrue(flow.receive(permit, 1, b"first"))
        self.assertIsNone(flow.consider(addressed=True))
        self.assertEqual([(turn.occurred_ns, turn.text) for turn in output_contexts[0]],
                         [(1_000_000, "first"), (9_000_000, "second")])
        self.assertEqual(flow.dispatch(VoiceCommand("leave", "guild", "operator")), "left")
        self.assertEqual(flow.dispatch(VoiceCommand("join", "guild", "operator", "123")), "joined")
        self.assertFalse(flow.receive(permit, 10, b"stale"))
        self.assertIsNone(flow.consider(addressed=True))
        self.assertEqual(len(output_contexts), 1)

    def test_decision_is_discarded_when_consent_is_revoked(self):
        deliveries = []

        def reason(history, why):
            self.assertEqual(history[0].speaker_id, "person")
            flow.set_speech_consent("123", "person", False)
            return MockDecision(True, "too late")

        flow = OfflineConversation(
            transcribe=lambda probe: "synthetic text", reason=reason,
            sink=lambda post: deliveries.append(post) or True,
            is_command_allowed=lambda cmd: True, fake_delivery_enabled=True,
        )
        self.assertEqual(flow.dispatch(VoiceCommand("join", "guild", "operator", "123")), "joined")
        self.assertTrue(flow.set_speech_consent("123", "person", True))
        permit = flow.begin_capture("123", "person", is_bot=False)
        self.assertTrue(flow.receive(permit, 1, b"synthetic probe"))
        self.assertIsNone(flow.consider(addressed=True))
        self.assertIsNone(flow.consider(addressed=True))
        self.assertEqual(deliveries, [])


if __name__ == "__main__":
    unittest.main()
