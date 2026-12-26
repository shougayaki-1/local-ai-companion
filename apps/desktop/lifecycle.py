"""Window lifecycle for the desktop console. Invoke only on the Tk thread."""

import sys

from apps.desktop.tray import Tray
from apps.desktop.mac_status import OPEN, PARK, QUIT, create_status_item


def create_tray(root, session):
    if sys.platform == "darwin":
        return MacDock(root, session)
    def on_hide(event):
        if event.widget is root and root.state() == "iconic":
            session.consent(False)

    root.bind("<Unmap>", on_hide, add="+")
    return Tray(root, session)


class MacDock:
    """Use the Tk application menu and Dock, without a background helper."""

    def __init__(self, root, session):
        import tkinter as tk

        self.root = root
        self.session = session
        self.hidden = False
        self.process = None  # Only Windows starts a separate process.
        self._closed = False
        self._tk_error = tk.TclError

        menu = tk.Menu(root, tearoff=False)
        # Aqua recognizes the first submenu named "apple" as the app menu.
        app = tk.Menu(menu, name="apple", tearoff=False)
        app.add_command(label="全停止してDockへ", command=self.park)
        app.add_command(label="テスト画面を開く", command=self.restore)
        menu.add_cascade(label="Local AI Companion", menu=app)
        root.configure(menu=menu)
        root.createcommand("::tk::mac::Quit", self._quit)
        root.createcommand("::tk::mac::ReopenApplication", self.restore)
        root.protocol("WM_DELETE_WINDOW", self._quit)
        root.bind("<Unmap>", self._unmap, add="+")
        root.bind("<Map>", self._map, add="+")
        self._status = create_status_item()

    def _unmap(self, event):
        # Children (e.g. combo boxes) can send events to the same binding.
        if event.widget is self.root and not self._closed:
            self._stop()

    def _map(self, event):
        if event.widget is self.root and self.hidden and not self._closed:
            self._restored()

    def _stop(self):
        self.session.consent(False)
        self.hidden = True

    def park(self):
        if self.hidden or self._closed:
            return
        self._stop()
        try:
            self.root.iconify()
        except self._tk_error:
            self.hidden = False
            self.session.status = "Dockに格納できません • 全停止中"

    def _restored(self):
        self.hidden = False
        self.session.consent(False)
        self.session.status = "復帰しました • 再度同意して開始してください"

    def restore(self):
        if self._closed:
            return
        try:
            if self.hidden or self.root.state() == "iconic":
                self._restored()
            self.root.deiconify()
            self.root.lift()
        except self._tk_error:
            self._stop()
            self.session.status = "復帰できません • 全停止中。再度開いてください"

    def poll(self):
        if self._closed:
            return True
        if self._status is not None:
            while self._status.actions:
                action = self._status.actions.popleft()
                if action == QUIT:
                    self._quit()
                    return True
                if action == PARK:
                    self.park()
                elif action == OPEN:
                    self.restore()
        # Also handle native Dock transitions without a Tk Map/Unmap event.
        try:
            state = self.root.state()
        except self._tk_error:
            self._stop()
            state = "iconic"
        if state == "iconic" and not self.hidden:
            self._stop()
        elif state in ("normal", "zoomed") and self.hidden:
            self._restored()
        if self._status is not None:
            session = self.session
            try:
                self._status.update(session.allowed, session.recognizing, session.responding,
                                    session.job is not None)
            except Exception:
                self._status.close()
                self._status = None
        return False

    def _quit(self):
        if not self._closed:
            self.close()
            self.root.destroy()

    def close(self):
        if not self._closed:
            self._closed = True
            self.session.consent(False)
            self.hidden = False
            if self._status is not None:
                self._status.close()
                self._status = None
