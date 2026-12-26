"""No display, audio, inference or native Mac frameworks required."""

import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from apps.desktop.lifecycle import create_tray
from apps.desktop.tray import Tray
from apps.desktop.voice_console import Session


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.root = Mock()
        self.root.state.return_value = "normal"
        self.session = Session(Mock())
        self.session.consent(True)
        self.session.set_reply(True)
        self.session.text = "sample"
        self.session.ask()
        self.pending = self.session.job

    def mac(self):
        self.menu = Mock()
        tkinter = SimpleNamespace(Menu=Mock(side_effect=[Mock(), self.menu]), TclError=RuntimeError)
        with patch.dict(sys.modules, {"tkinter": tkinter}), patch.object(sys, "platform", "darwin"):
            self.dock = create_tray(self.root, self.session)
        self.native = dict(call.args for call in self.root.createcommand.call_args_list)
        self.events = dict(call.args for call in self.root.bind.call_args_list)
        self.assertIsNone(self.dock.process)

    def assert_stopped(self):
        self.assertFalse(self.session.allowed or self.session.responding)
        self.assertFalse(self.session.text or self.session.answer or self.session.job)
        self.pending.cancel.assert_called_once()

    def test_windows_keeps_the_existing_helper(self):
        with patch.object(sys, "platform", "win32"):
            self.assertIsInstance(create_tray(self.root, self.session), Tray)
        on_hide = self.root.bind.call_args.args[1]
        self.root.state.return_value = "iconic"
        on_hide(SimpleNamespace(widget=Mock()))
        self.assertTrue(self.session.allowed)
        on_hide(SimpleNamespace(widget=self.root))
        self.assert_stopped()

    def test_app_menu_stops_before_iconify_and_reopen_needs_consent(self):
        self.mac()
        self.root.iconify.side_effect = self.assert_stopped
        self.menu.add_command.call_args_list[0].kwargs["command"]()
        self.dock.park()
        self.root.iconify.assert_called_once()
        self.assertTrue(self.dock.hidden)
        self.native["::tk::mac::ReopenApplication"]()
        self.root.deiconify.assert_called_once()
        self.assertFalse(self.dock.hidden)
        self.assert_stopped()
        self.assertIn("再度同意", self.session.status)

    def test_native_minimize_ignores_children_and_initial_map(self):
        self.mac()
        event = SimpleNamespace(widget=self.root)
        self.events["<Map>"](event)
        self.events["<Unmap>"](SimpleNamespace(widget=Mock()))
        self.assertTrue(self.session.allowed)
        self.events["<Unmap>"](event)
        self.assert_stopped()
        self.assertTrue(self.dock.hidden)
        self.events["<Map>"](event)
        self.assertFalse(self.dock.hidden)
        self.assertIn("再度同意", self.session.status)

    def test_poll_without_native_events(self):
        self.mac()
        self.root.state.return_value = "iconic"
        self.assertFalse(self.dock.poll())
        self.assertTrue(self.dock.hidden)
        self.assert_stopped()
        self.root.state.return_value = "normal"
        self.assertFalse(self.dock.poll())
        self.assertFalse(self.dock.hidden)
        self.assertIn("再度同意", self.session.status)

    def test_failed_iconify_stays_stopped(self):
        self.mac()
        self.root.iconify.side_effect = RuntimeError()
        self.dock.park()
        self.assert_stopped()
        self.assertFalse(self.dock.hidden)
        self.assertIn("全停止", self.session.status)

    def test_quit_is_idempotent(self):
        self.mac()
        self.native["::tk::mac::Quit"]()
        self.root.protocol.assert_called_once_with("WM_DELETE_WINDOW", self.dock._quit)
        self.dock.close()
        self.dock.restore()
        self.assert_stopped()
        self.assertTrue(self.dock.poll())
        self.root.destroy.assert_called_once()
        self.root.deiconify.assert_not_called()
