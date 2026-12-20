import unittest

from packages.speech.voice_ingress import CapturePermit, VoiceIngress


class VoiceIngressTests(unittest.TestCase):
    def setUp(self):
        self.seen = []
        self.voice = VoiceIngress(lambda *event: self.seen.append(event))

    def test_only_known_consented_humans_are_forwarded_with_speaker(self):
        self.assertFalse(self.voice.set_speech_consent("local-vc", "speaker-a", True))
        self.assertIsNone(self.voice.begin_capture("local-vc", "speaker-a", is_bot=False))
        self.assertTrue(self.voice.join("local-vc"))
        self.assertTrue(self.voice.set_speech_consent("local-vc", "speaker-a", True))
        self.assertTrue(self.voice.set_speech_consent("local-vc", "speaker-b", True))

        rejected = [
            self.voice.begin_capture("local-vc", "speaker-a", is_bot=True),
            self.voice.begin_capture("local-vc", "speaker-a", is_bot=None),
            self.voice.begin_capture("local-vc", "not-opted-in", is_bot=False),
            self.voice.begin_capture("local-vc", None, is_bot=False),
            self.voice.begin_capture("another-vc", "speaker-a", is_bot=False),
            CapturePermit("local-vc", "speaker-a"),
        ]
        for permit in rejected:
            self.assertFalse(self.voice.receive(permit, 10, b"not audio"))
        self.assertEqual(self.seen, [])

        first = self.voice.begin_capture("local-vc", "speaker-a", is_bot=False)
        second = self.voice.begin_capture("local-vc", "speaker-b", is_bot=False)
        self.assertTrue(self.voice.receive(first, 10, b"fixture-a"))
        self.assertTrue(self.voice.receive(second, 11, b"fixture-b"))
        self.assertEqual(self.seen, [("speaker-a", 10, b"fixture-a"), ("speaker-b", 11, b"fixture-b")])

    def test_pause_resume_revoke_and_leave_require_fresh_permits(self):
        self.voice.join("local-vc")
        self.voice.set_speech_consent("local-vc", "speaker-a", True)

        previous = self.voice.begin_capture("local-vc", "speaker-a", is_bot=False)
        self.voice.pause()
        self.assertFalse(self.voice.receive(previous, 10, b"fixture"))
        self.assertIsNone(self.voice.begin_capture("local-vc", "speaker-a", is_bot=False))
        self.voice.resume()
        self.assertFalse(self.voice.receive(previous, 11, b"fixture"))
        current = self.voice.begin_capture("local-vc", "speaker-a", is_bot=False)
        self.assertTrue(self.voice.receive(current, 12, b"fixture"))

        self.voice.set_speech_consent("local-vc", "speaker-a", False)
        self.assertFalse(self.voice.receive(current, 13, b"fixture"))
        self.assertIsNone(self.voice.begin_capture("local-vc", "speaker-a", is_bot=False))
        self.voice.set_speech_consent("local-vc", "speaker-a", True)
        self.assertFalse(self.voice.receive(current, 14, b"fixture"))
        current = self.voice.begin_capture("local-vc", "speaker-a", is_bot=False)

        self.voice.leave()
        self.assertTrue(self.voice.join("local-vc"))
        self.assertFalse(self.voice.receive(current, 15, b"fixture"))
        self.assertIsNone(self.voice.begin_capture("local-vc", "speaker-a", is_bot=False))
        self.assertEqual(self.seen, [("speaker-a", 12, b"fixture")])

    def test_old_capture_cannot_cancel_replacement(self):
        self.voice.join("local-vc")
        self.voice.set_speech_consent("local-vc", "speaker-a", True)
        old = self.voice.begin_capture("local-vc", "speaker-a", is_bot=False)
        new = self.voice.begin_capture("local-vc", "speaker-a", is_bot=False)
        self.voice.end_capture(old)
        self.assertFalse(self.voice.receive(old, 10, b"fixture"))
        self.assertTrue(self.voice.receive(new, 11, b"fixture"))
        self.voice.end_capture(new)
        self.assertFalse(self.voice.receive(new, 12, b"fixture"))


if __name__ == "__main__":
    unittest.main()
