import unittest

from packages.scheduler.speech_schedule import DecisionReason, SpeechSchedule


class SpeechScheduleSmokeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.now = 0
        self.draws: list[tuple[int, int]] = []

    def schedule(self, *answers: int, initiative: int = 50) -> SpeechSchedule:
        values = iter(answers)

        def draw(lo: int, hi: int) -> int:
            self.draws.append((lo, hi))
            value = next(values)
            self.assertTrue(lo <= value <= hi)
            return value

        return SpeechSchedule(initiative=initiative, clock=lambda: self.now, draw=draw)

    def test_default_off_pause_resume_and_leave(self):
        schedule = self.schedule(180, 30, 45)
        self.assertIsNone(schedule.request(addressed=True))
        schedule.resume()
        self.assertIsNone(schedule.request(addressed=True))
        schedule.join()
        schedule.pause()
        self.assertIsNone(schedule.request(addressed=True))
        schedule.resume()
        direct = schedule.request(addressed=True)
        self.assertEqual(direct.reason, DecisionReason.ADDRESSED)
        schedule.leave()
        self.assertFalse(schedule.finish(direct))
        self.assertIsNone(schedule.request(addressed=True))
        self.assertEqual(self.draws, [(30, 180)] * 3)

    def test_autonomous_eligibility_roll_does_not_force_a_post(self):
        schedule = self.schedule(30, 51, 180, 50, 65)
        schedule.join()
        self.now = 29
        self.assertIsNone(schedule.request())
        self.now = 30
        self.assertIsNone(schedule.request())
        self.now = 210
        request = schedule.request()
        self.assertEqual(request.reason, DecisionReason.AUTONOMOUS)
        self.assertIsNone(schedule.request(addressed=True))
        self.assertFalse(schedule.finish(request, speaking=True))
        self.assertEqual(self.draws, [(30, 180), (1, 100), (30, 180), (1, 100), (30, 180)])

    def test_address_priority_even_with_zero_initiative_and_topic_invalidation(self):
        schedule = self.schedule(30, 30, 30, 30, 30, initiative=0)
        schedule.join()
        self.now = 30
        self.assertIsNone(schedule.request())
        self.assertIsNone(schedule.request(addressed=True, speaking=True))
        self.assertIsNone(schedule.request(addressed=True, fresh=False))
        old = schedule.request(addressed=True)
        self.assertEqual(old.reason, DecisionReason.ADDRESSED)
        schedule.topic_changed()
        current = schedule.request(addressed=True)
        self.assertFalse(schedule.finish(old))
        self.assertTrue(schedule.finish(current))
        self.assertFalse(schedule.finish(current))
        self.assertFalse(schedule.finish(None))
        self.assertEqual(self.draws, [(30, 180)] * 5)


if __name__ == "__main__":
    unittest.main()
