"""Windows synthetic speech console. Only the UI thread mutates Session."""
import base64
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import subprocess
import time

from apps.worker.ollama import MUSE_GLIMMER_MODEL, OllamaClient
from packages.speech.voice_ingress import VoiceIngress
from packages.speech.vad import trim_wav
from apps.desktop.tray import Tray

MODELS = (MUSE_GLIMMER_MODEL, "qwen3.5:9b")

SAMPLES = ("こんにちは、今日はいい天気ですね。", "好きな食べ物は何ですか。", "明日は何をしましょうか。")


def speech(stage, data):
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    result = subprocess.run(
        [str(shell), "-NoProfile", "-NonInteractive", "-File",
         str(Path(__file__).with_name("synthetic.ps1")), stage],
        input=base64.b64encode(data) + b"\n", capture_output=True, check=True,
        creationflags=subprocess.CREATE_NO_WINDOW, timeout=20,
    )
    return base64.b64decode(result.stdout.strip(), validate=True)


def synthesize(sample):
    return speech("make", sample.encode())


def recognize(wave):
    trimmed = trim_wav(wave)
    if not trimmed:
        return ""
    return speech("asr", trimmed).decode().strip()


def reply(text, model=MUSE_GLIMMER_MODEL):
    if model not in MODELS:
        raise ValueError("unsupported local model")
    return OllamaClient(timeout=120).generate(
        model, "日本語で100文字以内で答えてください。\n" + text, transient=True
    ).text.strip()[:100]


class Session:
    def __init__(self, submit):
        self.submit = submit
        self.model = MODELS[0]
        self.gate = VoiceIngress(self._received)
        self.gate.join("local")
        self.allowed = False
        self.recognizing = False
        self.responding = False
        self.job = None
        self.permit = None
        self.text = self.answer = ""
        self.status = "合成音声の利用に同意して開始してください"

    def _cancel(self):
        if self.job:
            self.job.cancel()
            self.job = None
        if self.permit:
            self.gate.end_capture(self.permit)
            self.permit = None

    def consent(self, granted):
        self.allowed = granted is True
        self.gate.set_speech_consent("local", "sample", self.allowed)
        if not self.allowed:
            self.set_recognition(False)
            self.set_reply(False)
            self.status = "同意を撤回しました。表示内容を消去しました"
        else:
            self.status = "認識を有効にしてください"

    def set_recognition(self, enabled):
        self.recognizing = self.allowed and enabled
        if self.recognizing:
            self.gate.resume()
            self.status = "例文を選び、合成音声を受信してください"
        else:
            self.gate.pause()
            self._cancel()
            self.text = self.answer = ""
            self.status = "認識停止中"

    def set_reply(self, enabled):
        self.responding = self.allowed and enabled
        if not self.responding:
            self.answer = ""
            if self.job and self.stage == self.model:
                self._cancel()
            if self.text:
                self.status = "返信停止中"

    def sample_changed(self):
        self._cancel()
        self.text = self.answer = ""
        if self.recognizing:
            self.status = "例文を変更しました。再度受信してください"

    def _start(self, stage, fn, data):
        self.stage = stage
        self.status = stage + " • 処理中"
        self.job = self.submit(fn, data)

    def receive(self, sample):
        if self.job or not self.recognizing or sample not in SAMPLES:
            return
        self.permit = self.gate.begin_capture("local", "sample", is_bot=False)
        if self.permit:
            self.text = self.answer = ""
            self._start("音声合成", synthesize, sample)

    def _received(self, speaker, timestamp, wave):
        self._start("受信済み / 文字起こし", recognize, wave)

    def ask(self):
        if self.responding and self.text and not self.job:
            self.answer = ""
            model = self.model
            self._start(model, lambda text: reply(text, model), self.text)

    def select_model(self, model):
        if model in MODELS and model != self.model and not self.job:
            self.model = model
            self.answer = ""
            if self.text:
                self.status = "返信先を変更しました • " + model

    def poll(self):
        if not self.job:
            return
        if not self.job.done():
            state = "処理中" if self.job.running() else "前の処理の終了待ち"
            self.status = self.stage + " • " + state
            return
        job, self.job = self.job, None
        try:
            value = job.result()
            if value == "" and self.stage == "受信済み / 文字起こし":
                self.status = "音声を検出できませんでした。別の例文で再試行してください"
                return
            if not value:
                raise ValueError()
            if self.stage == "音声合成":
                if not self.gate.receive(self.permit, time.monotonic_ns() // 1_000_000, value):
                    raise ValueError()
                self.gate.end_capture(self.permit)
                self.permit = None
            elif self.stage == self.model:
                self.answer = value
                self.status = "返信完了"
            else:
                self.text = value
                self.status = "文字起こし完了"
        except Exception:
            self._cancel()
            hint = "Ollama とモデルの導入を確認" if self.stage == self.model else "Windows の日本語音声機能を確認"
            self.status = self.stage + " 失敗 • " + hint


def main():
    import tkinter as tk
    from tkinter import ttk

    root = tk.Tk()
    root.title("Local AI Companion  /  Windows")
    root.configure(bg="#edf4ff")
    root.minsize(620, 530)
    pool = ThreadPoolExecutor(max_workers=1)
    session = Session(pool.submit)
    tray = Tray(root, session)
    panel = tk.Frame(root, bg="white", padx=24, pady=18)
    panel.pack(fill="both", expand=True, padx=18, pady=18)

    def label(text, size=11, color="#183966"):
        widget = tk.Label(panel, text=text, bg="white", fg=color, anchor="w",
                          justify="left", wraplength=520, font=("Yu Gothic UI", size))
        widget.pack(fill="x", pady=4)
        return widget

    header = tk.Frame(panel, bg="white")
    header.pack(fill="x")
    tk.Label(header, text="音声テスト", font=("Yu Gothic UI", 19),
             bg="white", fg="#183966").pack(side="left")
    def park_window():
        for button, var in switches:
            var.set(False)
            button.configure(state="disabled")
        tray.park()

    park = ttk.Button(header, text="全停止してトレイへ", command=park_window)
    park.pack(side="right")
    label("トレイ格納時に同意を撤回します。開始済みの処理は終了まで残る場合があります。", 10)
    label("合成音声のみ   /   マイク・Discord 未接続   /   ファイル保存なし")
    controls = tk.Frame(panel, bg="white")
    controls.pack(fill="x", pady=8)
    switches = []
    for title, callback in [("合成音声に同意", session.consent),
                            ("受信・認識", session.set_recognition),
                            ("ローカル返信", session.set_reply)]:
        var = tk.BooleanVar()
        button = tk.Checkbutton(controls, text=title, variable=var, bg="white",
                                command=lambda f=callback, v=var: f(v.get()))
        button.pack(side="left", padx=5)
        switches.append((button, var))

    sample = ttk.Combobox(panel, values=SAMPLES, state="readonly", font=("Yu Gothic UI", 12))
    sample.current(0)
    sample.bind("<<ComboboxSelected>>", lambda event: session.sample_changed())
    sample.pack(fill="x", pady=6)
    actions = tk.Frame(panel, bg="white")
    actions.pack(fill="x", pady=6)
    receive = ttk.Button(actions, text="合成音声を受信", command=lambda: session.receive(sample.get()))
    ask = ttk.Button(actions, text="選択したモデルに質問", command=session.ask)
    receive.pack(side="left")
    ask.pack(side="left", padx=8)
    ttk.Button(actions, text="全停止・同意撤回", command=lambda: session.consent(False)).pack(side="right")
    status = label("", 11, "#125cc0")
    label("01   文字起こし", 10, "#125cc0")
    transcript = label("", 13)
    label("02   返信先 • インストール済みのモデルを選択", 10, "#125cc0")
    models = ttk.Combobox(panel, values=MODELS, state="readonly")
    models.current(0)
    models.bind("<<ComboboxSelected>>", lambda event: session.select_model(models.get()))
    models.pack(fill="x", pady=4)
    answer = label("", 13)

    def refresh():
        if tray.poll():
            return
        park.configure(state="disabled" if tray.process else "normal")
        session.poll()
        sample.configure(state="disabled" if session.job else "readonly")
        models.configure(state="disabled" if session.job else "readonly")
        models.set(session.model)
        for i, value in enumerate((session.allowed, session.recognizing, session.responding)):
            button, var = switches[i]
            var.set(value)
            enabled = tray.process is None and (not i or session.allowed)
            button.configure(state="normal" if enabled else "disabled")
        receive.configure(state="normal" if session.recognizing and not session.job else "disabled")
        ask.configure(state="normal" if session.responding and session.text and not session.job else "disabled")
        status.configure(text=session.status)
        transcript.configure(text=session.text or "—")
        answer.configure(text=session.answer or "—")
        root.after(500 if tray.hidden else 80, refresh)

    refresh()
    try:
        root.mainloop()
    finally:
        session.consent(False)
        pool.shutdown(wait=False, cancel_futures=True)
        tray.close()


if __name__ == "__main__":
    main()
