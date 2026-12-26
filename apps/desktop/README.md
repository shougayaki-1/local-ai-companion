# Desktop
リポジトリ直下で `python -m apps.desktop.voice_console` を実行します。

- [Windows の合成音声・通知領域](Windows.md)
- [macOS のアプリメニュー・Dock（実機未検証）](macOS.md)

### 共通の操作

1. 「テスト例文の利用に同意」「入力を有効化」をオンにします。
2. 例文を選び「テキストで入力」を押します。ここまではモデル不要です。
3. 導入済みのモデルを選び「ローカル返信」をオンにして「選択したモデルに質問」を押します。
   その入力だけがローカル Ollama に渡ります。会話履歴は推論には使いません。
4. 「会話履歴」で直近10往復を確認できます。「履歴を消去」は履歴だけを消します。
   現在の入力・返信も消す場合は「全停止・同意撤回」を押します。
   入力停止、返信停止、格納、最小化、終了でも履歴は消えます。
5. 「例文とモデルを保存」を押すと選択した例文番号とモデル名だけを
   Windows は `%LOCALAPPDATA%\LocalAICompanion\voice-console.json`、
   macOS は `~/Library/Application Support/LocalAICompanion/voice-console.json` に保存します。
   再起動時に破損した設定は無視します。同意・入力・返信は毎回オフです。

Tauri 2、macOS 専用ステータスアイコン、自動起動は未対応です。
