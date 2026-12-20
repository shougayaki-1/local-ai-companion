# 音声操作のローカルコマンドPoC (#12)

`apps/controller/voice_commands.py` は `join`／`leave`／`pause`／`resume` のローカルディスパッチです。Discord接続やSlashコマンドの登録は行いません。

- 権限判定が未接続なら既定拒否。将来のDiscordアダプターで、認証済みインタラクションから操作ユーザー・サーバー・現在のVCを得て、管理者/許可ユーザーと対象サーバーの権限を検証します。本文などの自己申告IDは使わないでください。
- `join` は操作者がいるVCだけを対象にし、同時に1つのVCだけを扱います。認識再開には同じVCへの在席が必要です。停止と退出は同じサーバーの許可ユーザーならVCを出た後でも可能です。
- 音声認識の本人同意は音声入力ゲート側の別条件です。これらの操作は同意を付与せず、既存の音声入力用 `VoiceIngress` と同じ同期メソッドに接続できます。
- `quiet`／`talk`／`status`／`privacy`／`forgetme`、本物のDiscordでの登録・権限・VC状態同期は未実装です。

ルートで `python3 -m unittest discover -s tests -p test_voice_commands.py`。合成ユーザーと偽の音声ポートのみを使い、資格情報、音声ファイル、ネットワークは不要です。
