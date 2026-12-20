# Local AI Companion

Discord VC向けローカルAI雑談コンパニオン。macOS / Windows、Ollama、Whisper、LAN分散処理。原則無料、MIT。現在は設計・技術検証段階。

設計正本: [仕様書](docs/SPECIFICATION.md)。実装前に音声受信と読み上げBotの互換性を検証する。
## オフライン開発の入口
Python 3.12 を用意し、リポジトリ直下で実行します。追加パッケージは不要です。

```sh
# macOS
python3.12 -m apps.controller --check
python3.12 -m apps.worker --check
python3.12 -m unittest discover -s tests -v
```

```powershell
# Windows
py -3.12 -m apps.controller --check
py -3.12 -m apps.worker --check
py -3.12 -m unittest discover -s tests -v
```

`--check` は起動前の読み込み確認のみで、接続、録音、サーバー待受けを開始しません。
`apps/` は実行入口、`packages/` は共通部品、`tests/` は合成検査、`benchmarks/` は計測用です。
Web/デスクトップはまだ空の入口です。CI は macOS・Windows で短い標準ライブラリの検査を実行し、ファイル名から私用データの誤登録を検知します（ファイル内容の秘密検査ではありません）。pytest / Vitest / Playwright と実機検証は後続です。
