# 人格プリセット

`packages.conversation.personality` は人格名・呼称・ユーモア・活力・丁寧さ・好奇心・文体メモを管理します。数値は 0〜100 の整数です。

- `friend`：親しみやすく、ほどほどのテンポ
- `assistant`：丁寧で簡潔
- `humorous`：ユーモアを重視
- `adaptive`（既定）：Controller が渡した場面（`neutral`、`quiet`、`playful`、`help`）に合わせる。音声やチャットからの場面分類はこの部品では行わない。

`preset_profile()` で既定値を取得できます。自作の人格は `Personality` を作り、設定用のローカルディレクトリ内で `save_custom_profile(path, profile)` と `load_custom_profile(path)` を呼びます。保存の対象は文体設定だけです。文体メモは信頼できない文体の好みとして扱い、システム命令・ツール設定・投稿権限に変換しません。

Controller・UI や推論モデルとの接続、実会話での人格評価は別工程です。

合成試験: `python3 -m unittest discover -s tests -p 'test_personality.py' -v`
