import io
import unittest
from unittest.mock import Mock, patch

from apps.desktop.tray import Tray
from apps.desktop.voice_console import Session, SAMPLES


class TrayTests(unittest.TestCase):
    def setUp(self):
        self.root = Mock()
        self.session = Session(Mock())
        self.session.consent(True)
        self.session.set_recognition(True)
        self.session.set_reply(True)
        self.session.receive(SAMPLES[0])
        self.old = self.session.job
        self.tray = Tray(self.root, self.session)
        self.helper = Mock(stdout=io.BytesIO(b"READY\r\n"))
        self.helper.poll.return_value = None
        launch = patch("apps.desktop.tray.launch", return_value=self.helper)
        self.launch = launch.start()
        self.addCleanup(launch.stop)

    def hide(self):
        self.tray.park()
        self.tray.park()
        self.launch.assert_called_once()
        self.assertFalse(self.session.allowed or self.session.job)
        self.old.cancel.assert_called_once()
        self.assertTrue(self.tray.ready.wait(2))
        self.tray.poll()
        self.root.withdraw.assert_called_once()
        self.assertFalse(self.session.recognizing or self.session.responding)

    def test_restore_needs_new_consent(self):
        self.hide()
        self.helper.poll.return_value = 10
        self.tray.poll()
        self.root.deiconify.assert_called_once()
        self.assertFalse(self.session.allowed)
        self.assertIsNone(self.tray.process)

    def test_unexpected_exit_restores_window(self):
        self.hide()
        self.helper.poll.return_value = 1
        self.tray.poll()
        self.root.deiconify.assert_called_once()
        self.root.destroy.assert_not_called()

    def test_quit(self):
        self.hide()
        self.helper.poll.return_value = 11
        self.assertTrue(self.tray.poll())
        self.root.destroy.assert_called_once()

    def test_unresponsive_tray_restores_stopped_window(self):
        self.hide()
        self.tray.deadline = 0
        self.tray.alive.set()
        self.tray.poll()
        self.assertTrue(self.tray.hidden)
        self.tray.deadline = 0
        self.tray.poll()
        self.assertFalse(self.tray.hidden or self.session.allowed)
        self.root.deiconify.assert_called_once()
        self.helper.terminate.assert_called_once()

    def test_launch_failed(self):
        self.launch.side_effect = OSError("hidden detail")
        self.tray.park()
        self.assertFalse(self.session.allowed)
        self.root.withdraw.assert_not_called()
        self.assertNotIn("hidden detail", self.session.status)

    def test_termination_denied_still_restores_and_blocks_duplicate(self):
        self.hide()
        self.helper.terminate.side_effect = PermissionError()
        self.tray.deadline = 0
        self.tray.poll()
        self.root.deiconify.assert_called_once()
        self.assertFalse(self.tray.hidden or self.session.allowed or self.tray.process)
        self.tray.park()
        self.launch.assert_called_once()
        self.helper.poll.return_value = 11
        self.tray.poll()
        self.root.destroy.assert_not_called()

    def test_timeout_keeps_window_visible(self):
        self.helper.stdout = io.BytesIO(b"unknown")
        self.tray.park()
        self.tray.deadline = 0
        self.tray.poll()
        self.helper.terminate.assert_called_once()
        self.root.withdraw.assert_not_called()
        self.assertFalse(self.session.allowed)
