"""Local sample console. Only the UI thread mutates Session."""
import base64
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import sys
import subprocess
import time

from apps.worker.ollama import MUSE_GLIMMER_MODEL, OllamaClient
from packages.speech.voice_ingress import VoiceIngress
from packages.speech.vad import trim_wav
from apps.desktop.history import HistoryView
from apps.desktop.lifecycle import create_tray
from apps.desktop.preferences import MODELS, SAMPLES, load_preferences, save_preferences
from apps.desktop.startup import load_startup, save_startup

CHECK = "Ollama 接続確認"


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
    def __init__(self, submit, history=None):
        self.submit = submit
        self.history = history
        self.on_revoke = None
        self.model = MODELS[0]
        self.available = None
        self.gate = VoiceIngress(self._received)
        self.gate.join("local")
        self.allowed = False
        self.recognizing = False
        self.responding = False
        self.job = None
        self.permit = None
        self.text = self.answer = ""
        self.status = "例文の利用に同意して開始してください"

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
            if self.on_revoke:
                self.on_revoke()
        else:
            self.status = "例文を選択し、入力を有効にしてください"

    def set_recognition(self, enabled):
        self.recognizing = self.allowed and enabled
        if self.recognizing:
            self.gate.resume()
            self.status = "入力方法を選択してください"
        else:
            self.gate.pause()
            self._cancel()
            self.text = self.answer = ""
            if self.history is not None:
                self.history.clear()
            self.status = "入力停止中"

    def set_reply(self, enabled):
        self.responding = self.allowed and enabled
        if not self.responding:
            self.answer = ""
            if self.history is not None:
                self.history.clear()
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

    def use_sample(self, sample):
        if self.job or not self.allowed or not self.recognizing or sample not in SAMPLES:
            return
        self.text = sample
        self.answer = ""
        self.status = "例文を入力しました • 音声認識なし"

    def _received(self, speaker, timestamp, wave):
        self._start("受信済み / 文字起こし", recognize, wave)

    def ask(self):
        if self.responding and self.text and not self.job:
            self.answer = ""
            model = self.model
            self._start(model, lambda text: reply(text, model), self.text)

    def check_connection(self):
        if not self.job:
            self.available = None
            self._start(CHECK, lambda choices: OllamaClient(timeout=4).installed(choices), MODELS)

    def select_model(self, model):
        if model in MODELS and model != self.model and not self.job:
            self.model = model
            self.answer = ""
            self.status = self.connection_status() if self.available is not None else "返信先を変更しました • " + model

    def connection_status(self):
        if self.model in self.available:
            return "接続済み • 返信先を確認しました • " + self.model
        if self.available:
            return "接続済み • 「接続・設定」で導入済みの返信先に切り替えてください"
        return "接続済み • 対応モデルが見つかりません"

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
            if self.stage == CHECK:
                self.available = value
                self.status = self.connection_status()
                return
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
                if self.history is not None:
                    self.history.add(self.text, value, self.model)
                self.status = "返信完了"
            else:
                self.text = value
                self.status = "文字起こし完了"
        except Exception:
            self._cancel()
            if self.stage in (self.model, CHECK):
                self.available = None
                self.status = "応答を確認できません • Ollama を起動し「接続確認」を押してください"
                return
            hint = "Windows の日本語音声機能を確認"
            self.status = self.stage + " 失敗 • " + hint


def main():
    import tkinter as tk
    from tkinter import ttk

    root = tk.Tk()
    root.title("Local AI Companion")
    root.configure(bg="#edf4ff")
    pool = ThreadPoolExecutor(max_workers=1)
    session = Session(pool.submit)
    tray = create_tray(root, session)
    prefs = load_preferences()
    session.model, selected = prefs or (MODELS[0], 0)
    shell = tk.Frame(root, bg="white", padx=16, pady=10)
    shell.pack(fill="both", expand=True, padx=10, pady=10)
    tabs = ttk.Notebook(shell)
    panel = tk.Frame(tabs, bg="white", padx=10, pady=6)
    log = tk.Frame(tabs, bg="white")
    tabs.add(panel, text="  入力・返信  ")
    tabs.add(log, text="  会話履歴  ")
    settings = ttk.Frame(tabs, padding=16)
    tabs.add(settings, text="  接続・設定  ")
    history = HistoryView(log)
    session.history = history

    def label(text, size=11, color="#183966"):
        widget = tk.Label(panel, text=text, bg="white", fg=color, anchor="w",
                          justify="left", wraplength=520, font=("Yu Gothic UI", size))
        widget.pack(fill="x", pady=4)
        return widget

    header = tk.Frame(shell, bg="white")
    header.pack(fill="x")
    tk.Label(header, text="ローカル会話テスト", font=("Yu Gothic UI", 16),
             bg="white", fg="#183966").pack(side="left")
    def park_window():
        for button, var in switches:
            var.set(False)
            button.configure(state="disabled")
        tray.park()

    destination = "Dock" if sys.platform == "darwin" else "トレイ"
    park = ttk.Button(header, text="全停止して" + destination + "へ", command=park_window)
    park.pack(side="right")
    ttk.Button(header, text="全停止・同意撤回", command=lambda: session.consent(False)).pack(side="right", padx=6)
    tk.Label(shell, bg="white", fg="#183966", text="格納で同意と履歴を消去します。開始済みの処理は完了まで残る場合があります。").pack(anchor="w")
    controls = tk.Frame(shell, bg="white")
    controls.pack(fill="x", pady=8)
    switches = []
    for title, callback in [("テスト例文の利用に同意", session.consent),
                            ("入力を有効化", session.set_recognition),
                            ("ローカル返信", session.set_reply)]:
        var = tk.BooleanVar()
        button = tk.Checkbutton(controls, text=title, variable=var, bg="white",
                                command=lambda f=callback, v=var: f(v.get()))
        button.pack(side="left", padx=5)
        switches.append((button, var))

    status = tk.Label(shell, bg="white", fg="#125cc0", anchor="w")
    status.pack(fill="x", pady=4)
    tabs.pack(fill="both", expand=True)
    label("01   テスト例文  /  マイク・Discord 未接続", 10, "#125cc0")
    sample = ttk.Combobox(panel, values=SAMPLES, state="readonly", font=("Yu Gothic UI", 12))
    sample.current(selected)
    sample.bind("<<ComboboxSelected>>", lambda event: session.sample_changed())
    sample.pack(fill="x", pady=6)
    actions = tk.Frame(panel, bg="white")
    actions.pack(fill="x", pady=6)
    receive = ttk.Button(actions, text="合成音声を受信", command=lambda: session.receive(sample.get()))
    ask = ttk.Button(actions, text="選択したモデルに質問", command=session.ask)
    if sys.platform == "win32":
        receive.pack(side="left")
    direct = ttk.Button(actions, text="テキストで入力", command=lambda: session.use_sample(sample.get()))
    direct.pack(side="left", padx=5)
    ask.pack(side="left", padx=8)
    transcript = label("", 13)
    label("02   返信先 • インストール済みのモデルを選択", 10, "#125cc0")
    model_row = ttk.Frame(panel)
    model_row.pack(fill="x", pady=4)
    models = ttk.Combobox(model_row, values=MODELS, state="readonly")
    models.set(session.model)
    models.bind("<<ComboboxSelected>>", lambda event: session.select_model(models.get()))
    models.pack(side="left", fill="x", expand=True)
    check = ttk.Button(model_row, text="接続確認", command=session.check_connection)
    check.pack(side="right", padx=4)
    ttk.Label(settings, text="ローカル Ollama   /   127.0.0.1:11434").pack(anchor="w")
    ttk.Label(settings, text="モデル一覧だけを確認します。質問の再送とモデルの取得は行いません。").pack(anchor="w", pady=6)
    diagnostic = ttk.Button(settings, text="接続確認", command=session.check_connection)
    diagnostic.pack(anchor="w")
    choices = {}
    for name in MODELS:
        button = ttk.Button(settings, command=lambda model=name: session.select_model(model))
        button.pack(anchor="w", pady=3)
        choices[name] = button
    ttk.Label(settings, text="切替後は「入力・返信」で質問してください。").pack(anchor="w")
    ttk.Separator(settings).pack(fill="x", pady=12)
    startup = tk.BooleanVar(value=load_startup())
    ttk.Checkbutton(settings, text="ログイン時の自動起動を希望する", variable=startup).pack(anchor="w")
    ttk.Label(settings, text="希望設定だけを保存します。OSへの登録は行わず、自動起動しません。").pack(anchor="w", pady=4)

    def save_choice():
        try:
            save_startup(startup.get())
            saved.configure(text="希望設定を保存しました • " + ("オン" if startup.get() else "オフ"))
        except (OSError, ValueError):
            saved.configure(text="保存できませんでした。保存先を確認してください")

    ttk.Button(settings, text="起動希望を保存", command=save_choice).pack(anchor="w")
    saved = ttk.Label(settings)
    saved.pack(anchor="w", pady=3)
    response = tk.Frame(panel, bg="white")
    answer = tk.Text(response, height=3, width=1, wrap="char", undo=False,
                     state="disabled", relief="flat", bg="#f2f7ff", fg="#183966",
                     font=("Yu Gothic UI", 12), exportselection=False)
    scrollbar = ttk.Scrollbar(response, command=answer.yview)
    answer.configure(yscrollcommand=scrollbar.set)
    scrollbar.pack(side="right", fill="y")
    answer.pack(fill="both", expand=True)

    def show_answer(value):
        if answer.get("1.0", "end-1c") != value:
            answer.configure(state="normal")
            answer.delete("1.0", "end")
            answer.insert("1.0", value)
            answer.configure(state="disabled")
            answer.yview_moveto(0)

    def redact():
        transcript.configure(text="—")
        show_answer("—")
        for _, var in switches:
            var.set(False)
        root.update_idletasks()

    session.on_revoke = redact

    def save():
        try:
            save_preferences(session.model, sample.current())
            note.configure(text="保存しました。次回も同意と入力はオフで開始します")
        except (OSError, ValueError):
            note.configure(text="設定を保存できませんでした")

    footer = tk.Frame(panel, bg="white")
    footer.pack(side="bottom", fill="x", pady=5)
    ttk.Button(footer, text="例文とモデルを保存", command=save).pack(side="left")
    note = tk.Label(footer, bg="white", fg="#183966",
                    text="保存済みの設定を復元しました" if prefs else "履歴と同意は保存しません")
    note.pack(side="left", padx=6)
    response.pack(fill="both", expand=True)

    refresh_id = None

    def cancel_refresh(event):
        if event.widget is root and refresh_id is not None:
            root.after_cancel(refresh_id)

    root.bind("<Destroy>", cancel_refresh, add="+")

    def refresh():
        nonlocal refresh_id
        refresh_id = None
        if tray.poll():
            return
        park.configure(state="disabled" if tray.process else "normal")
        session.poll()
        idle = not session.job and not tray.hidden and tray.process is None
        for button in (check, diagnostic):
            button.configure(state="normal" if idle else "disabled")
        for name, button in choices.items():
            present = name in (session.available or ())
            state = "未確認" if session.available is None else ("導入済み" if present else "未検出")
            action = "選択中" if name == session.model else "選択"
            button.configure(text=f"{name}    {state}    {action}",
                             state="normal" if idle and present and name != session.model else "disabled")
        sample.configure(state="disabled" if session.job else "readonly")
        models.configure(state="disabled" if session.job else "readonly")
        models.set(session.model)
        for i, value in enumerate((session.allowed, session.recognizing, session.responding)):
            button, var = switches[i]
            var.set(value)
            enabled = tray.process is None and (not i or session.allowed)
            button.configure(state="normal" if enabled else "disabled")
        receive.configure(state="normal" if session.recognizing and not session.job else "disabled")
        direct.configure(state="normal" if session.recognizing and not session.job else "disabled")
        ask.configure(state="normal" if session.responding and session.text and not session.job else "disabled")
        status.configure(text=session.status)
        transcript.configure(text=session.text or "—")
        show_answer(session.answer or "—")
        refresh_id = root.after(500 if tray.hidden else 80, refresh)

    refresh()
    # Include the reply area and footer in the minimum size at the active DPI.
    root.update_idletasks()
    root.minsize(max(650, root.winfo_reqwidth()), max(560, root.winfo_reqheight()))
    try:
        root.mainloop()
    finally:
        session.on_revoke = None
        session.history = None  # Tk widgets are already destroyed on normal exit.
        session.consent(False)
        pool.shutdown(wait=False, cancel_futures=True)
        tray.close()


if __name__ == "__main__":
    main()
