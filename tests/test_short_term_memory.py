import unittest

from packages.memory.short_term import ShortTermMemory


class ShortTermMemoryTests(unittest.TestCase):
    def test_default_bound_and_capture_time_order(self):
        memory = ShortTermMemory()
        session = memory.start()
        a = memory.grant(session, "speaker-a", is_bot=False)
        b = memory.grant(session, "speaker-b", is_bot=False)
        for i in range(43, -1, -1):
            self.assertTrue(memory.append(a if i % 2 else b, occurred_ns=i, text=str(i), is_bot=False))
        context = memory.context(session)
        self.assertEqual(len(context), 40)
        self.assertEqual([turn.occurred_ns for turn in context], list(range(4, 44)))
        self.assertEqual([turn.speaker_id for turn in context[:2]], ["speaker-b", "speaker-a"])
        memory.append(b, occurred_ns=43, text="tie", is_bot=False)
        self.assertEqual([turn.text for turn in memory.context(session)[-2:]], ["43", "tie"])

    def test_revoke_removes_only_speaker_and_fences_delayed_input(self):
        memory = ShortTermMemory()
        session = memory.start()
        a = memory.grant(session, "speaker-a", is_bot=False)
        b = memory.grant(session, "speaker-b", is_bot=False)
        memory.append(a, occurred_ns=1, text="first", is_bot=False)
        memory.append(b, occurred_ns=2, text="second", is_bot=False)
        memory.revoke(session, "speaker-a")
        self.assertEqual([turn.text for turn in memory.context(session)], ["second"])
        fresh = memory.grant(session, "speaker-a", is_bot=False)
        self.assertFalse(memory.append(a, occurred_ns=3, text="delayed old turn", is_bot=False))
        self.assertTrue(memory.append(fresh, occurred_ns=4, text="new turn", is_bot=False))

    def test_ignores_bot_unconsented_and_old_session(self):
        memory = ShortTermMemory()
        session = memory.start()
        self.assertIsNone(memory.grant(session, "bot", is_bot=True))
        self.assertFalse(memory.append(None, occurred_ns=0, text="no consent", is_bot=False))
        stamp = memory.grant(session, "human", is_bot=False)
        self.assertFalse(memory.append(stamp, occurred_ns=0, text="bot input", is_bot=True))
        self.assertFalse(memory.append(stamp, occurred_ns=0, text="x" * 1001, is_bot=False))
        self.assertTrue(memory.append(stamp, occurred_ns=1, text="eligible", is_bot=False))
        memory.leave(session)
        self.assertEqual(memory.context(session), ())
        next_session = memory.start()
        self.assertFalse(memory.append(stamp, occurred_ns=2, text="late old session", is_bot=False))
        self.assertEqual(memory.context(next_session), ())
