# Discord専用テキストチャンネルへの一度限りの試験投稿

専用テストBot・非公開サーバー・**通常のテキストチャンネル**を使用し、利用者がその投稿を明示的に承認した場合だけ実行します。先に[読み取り専用preflight](DISCORD-PREFLIGHT.md)と同じ方法でBot ID・サーバーID・チャンネルIDと種別を照合し、一致したときだけ [Create Message](https://docs.discord.com/developers/resources/message#create-message) を1回呼び出します。権限変更、参加、読み取り履歴取得、削除はしません。保存された通知音設定や別Botの反応は変更・検証しません。

```sh
python -m apps.controller.discord_send_once --confirm-private-test-send --bot-id BOT_ID --guild-id TEST_GUILD_ID --channel-id TEST_CHANNEL_ID
```

Tokenは運用時に既存資格情報経路からのみ渡し、引数・チャット・ログ・Gitに書かないでください。メッセージは固定でメンションとDiscord内蔵TTSは無効です。任意テキストは受けません。別途ローカルのMuse Glimmer 1.5が7×8に正しく答えたと**実測済みの場合だけ**、`--muse-smoke-content` で決め打ちのMuse確認文を選べます。このツール自身はモデルを呼ばず、推論結果を検証しません。

`discord_test_message_confirmed` は期待するチャンネルに期待Botの投稿IDが応答したことを示します。タイムアウトや応答欠落では、投稿自体が成功済みかもしれないため自動再試行しません。重複送信を避け、手元のDiscordで確認してください。本PRでは実投稿は行っていません。
