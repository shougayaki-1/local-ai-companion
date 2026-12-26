import unittest


class HistoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            import tkinter as tk
        except ImportError:
            raise unittest.SkipTest("Tk is unavailable")
        try:
            cls.root = tk.Tk()
        except tk.TclError as error:
            raise unittest.SkipTest(f"Tk display unavailable: {error}")
        cls.root.withdraw()
        cls.addClassCleanup(cls.root.destroy)

    def setUp(self):
        from apps.desktop.history import HistoryView

        self.view = HistoryView(self.root)
        self.addCleanup(self.view._body.master.destroy)

    def content(self):
        return self.view._body.get("1.0", "end-1c")

    def test_bounded_chronological_history(self):
        for index in range(12):
            self.view.add(f"例文{index:02}", f"返信{index:02}", "ローカル")
        content = self.content()
        self.assertNotIn("例文00", content)
        self.assertNotIn("返信01", content)
        self.assertEqual(content.count("ローカル"), 10)
        self.assertLess(content.index("例文02"), content.index("返信11"))

    def test_no_incomplete_exchange_and_read_only(self):
        self.view.add("例文", "  ", "ローカル")
        self.assertNotIn("例文", self.content())
        self.view.add("合成テスト", "一行目\n二行目", "ローカル")
        self.view._body.insert("end", "追記")
        self.assertNotIn("追記", self.content())
        self.assertIn("一行目\n二行目", self.content())
        self.assertFalse(self.view._body.tk.getboolean(self.view._body.cget("undo")))
        self.assertTrue(self.view._body.cget("yscrollcommand"))

    def test_clear_removes_text_and_future_renders_do_not_restore_it(self):
        self.view.add("古い例文", "前の返信", "モデルA")
        self.view._clear.invoke()
        self.view.clear()
        self.assertFalse(self.view._turns)
        self.assertNotIn("前の返信", self.content())
        self.view.add("新しい例文", "新しい返信", "モデルB")
        self.assertNotIn("古い例文", self.content())
        self.assertNotIn("モデルA", self.content())
        self.assertIn("新しい返信", self.content())
