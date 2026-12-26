"""In-memory view of completed synthetic exchanges for one consent period."""

from collections import deque


class HistoryView:
    def __init__(self, parent):
        import tkinter as tk
        from tkinter import ttk

        self._turns = deque(maxlen=10)
        frame = ttk.Frame(parent)
        frame.pack(fill="both", expand=True, pady=(6, 0))
        header = ttk.Frame(frame)
        header.pack(fill="x")
        self._title = ttk.Label(header, foreground="#125cc0")
        self._title.pack(side="left")
        self._clear = ttk.Button(header, text="履歴を消去", command=self.clear)
        self._clear.pack(side="right")

        self._body = tk.Text(
            frame, width=1, height=5, wrap="char", state="disabled",
            undo=False, exportselection=False, relief="flat", padx=10, pady=6,
            foreground="#183966", background="#f2f7ff", font="TkTextFont",
        )
        scroll = ttk.Scrollbar(frame, orient="vertical", command=self._body.yview)
        scroll.pack(side="right", fill="y")
        self._body.configure(yscrollcommand=scroll.set)
        self._body.pack(fill="both", expand=True)
        self._body.tag_configure("speaker", foreground="#125cc0", spacing1=3)
        self._body.tag_configure("empty", foreground="#516780")
        self._render()

    def add(self, text: str, answer: str, model: str) -> None:
        """Call once per successful reply, including intentional repeated prompts."""
        if all(value.strip() for value in (text, answer, model)):
            self._turns.append((text, answer, model))
            self._render()

    def clear(self) -> None:
        if self._turns:
            self._turns.clear()
            self._render()

    def _render(self) -> None:
        count = len(self._turns)
        self._title.configure(text=f"会話履歴   {count} / {self._turns.maxlen} 往復")
        self._clear.configure(state="normal" if count else "disabled")
        body = self._body
        body.configure(state="normal")
        try:
            body.delete("1.0", "end")
            if not count:
                body.insert("end", "返信が届くと、ここに直近の会話が表示されます。", "empty")
            for index, (text, answer, model) in enumerate(self._turns):
                if index:
                    body.insert("end", "\n\n")
                body.insert("end", "合成音声  ", "speaker")
                body.insert("end", text)
                body.insert("end", f"\n{model}  ", "speaker")
                body.insert("end", answer)
            body.see("end")
        finally:
            body.configure(state="disabled")
