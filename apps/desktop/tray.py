"""Explicit, stopped-only Windows tray mode. All UI calls run on Tk's thread."""
import os
from pathlib import Path
import subprocess
import threading
import time


def launch():
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    return subprocess.Popen(
        [str(shell), "-NoProfile", "-NonInteractive", "-STA", "-File",
         str(Path(__file__).with_name("tray.ps1")), "-OwnerId", str(os.getpid())],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )


class Tray:
    def __init__(self, root, session):
        self.root = root
        self.session = session
        self.process = None
        self.retired = None
        self.hidden = False

    def park(self):
        if self.process is not None:
            return
        self.session.consent(False)
        if self.retired is not None and self.retired.poll() is None:
            self.session.status = "前のトレイを終了できません • アプリを再起動してください"
            return
        self.session.status = "全停止しました • トレイを準備中"
        try:
            self.process = launch()
        except (OSError, KeyError, AttributeError):
            self.session.status = "トレイを起動できません • 全停止中"
            return
        self.deadline = time.monotonic() + 10
        self.ready = threading.Event()
        self.alive = threading.Event()
        threading.Thread(target=self._read, args=(self.process.stdout, self.ready, self.alive),
                         daemon=True).start()

    @staticmethod
    def _read(pipe, ready, alive):
        try:
            with pipe:
                if pipe.readline(16).strip() == b"READY":
                    ready.set()
                    while pipe.readline(16).strip() == b"ALIVE":
                        alive.set()
        except OSError:
            pass

    def poll(self):
        if self.process is None:
            return
        code = self.process.poll()
        if code is not None:
            self.process = None
            self.hidden = False
            if code == 11 and self.ready.is_set():
                self.root.destroy()
                return True
            self.session.status = ("復帰しました • 再度同意して開始してください"
                                   if code == 10 else "トレイが終了しました • 全停止中")
            self.root.deiconify()
            self.root.lift()
        elif self.hidden:
            if self.alive.is_set():
                self.alive.clear()
                self.deadline = time.monotonic() + 10
            elif time.monotonic() >= self.deadline:
                self.close()
                self.hidden = False
                self.root.deiconify()
                self.root.lift()
                self.session.status = "トレイが応答しません • 全停止中"
        else:
            if self.ready.is_set():
                self.deadline = time.monotonic() + 10
                self.session.consent(False)
                self.root.withdraw()
                self.hidden = True
            elif time.monotonic() >= self.deadline:
                self.close()
                self.session.status = "トレイ起動タイムアウト • 全停止中"

    def close(self):
        process, self.process = self.process, None
        if process is None:
            return
        try:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=1)
        except (OSError, subprocess.TimeoutExpired):
            # Never leave Tk hidden or accept later commands from this helper.
            self.retired = process
