# Discord接続準備確認（読み取り専用）

実運用にはまだ接続しません。これは、**本人が用意・承認した専用Botと非公開テストサーバー**で、認証できるBotと指定したチャンネルのメタデータが一致するかだけを確認するワンショットです。サーバーへの招待・Bot設定変更はしません。試験対象が専用で非公開であることは実行者が確認してください。このツールはアクセス設定を監査しません。

Bot Tokenは既存の資格情報プロバイダーが読む `LOCAL_AI_COMPANION_DISCORD_BOT_TOKEN` に、実行時だけ安全な既存経路で渡します。Tokenを端末のコマンド引数、設定ファイル、GitHub、チャット、シェル履歴に入力しないでください。人間のDiscordアカウントのTokenは使いません。

専用BotユーザーID、テストサーバーID、テストチャンネルIDと種別（`text` または通常の `voice`）がすべて分かり、実行を承認した場合にだけ手元で実行します。以下の大文字IDは実際の値に置き換えるためのプレースホルダーです。

```sh
python -m apps.controller.discord_preflight --confirm-private-test --bot-id BOT_ID --guild-id TEST_GUILD_ID --channel-id TEST_CHANNEL_ID --channel-kind voice
```

Discord公式の[認証済みBotメタデータ](https://docs.discord.com/developers/resources/user#get-current-user)と[チャンネルメタデータ](https://docs.discord.com/developers/resources/channel#get-channel)を順にGETします。HTTPS接続先は `discord.com` 固定、ソケットI/Oと読み込み時間・レスポンスサイズを制限し、プロキシ、リダイレクト、再試行はありません。成功でも確認済みの状態だけを表示し、ID、名前、API本文、Tokenは出力しません。403/404は「対象を確認できない」と扱います。

**成功が示すのは、期待するBotで指定先のチャンネル情報が確認できたことだけ**です。閲覧履歴の取得、送信可否、VCに入れるか、音声受信/録音、参加者の同意、読み上げBot、Slashコマンドは試しません。実接続はこのPRでは未実施です。

合成検査（接続先はスタブ、実Token不要）: `python -m unittest discover -s tests -p test_discord_preflight.py`。
