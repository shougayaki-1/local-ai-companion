# 専用VCでの無音参加・離脱（Issue #11 の先行試作）

既存の[読み取り専用確認](DISCORD-PREFLIGHT.md)の次に、本人が明示的に承認した専用Bot・非公開テストサーバー・通常VCの1か所だけで試すワンショットです。**ミュート・スピーカーミュートで接続し、受信・再生・録音・投稿・履歴取得はしません。** 認証・チャンネル・実効権限を照合し、すでにVCにいるBotは動かしません。接続は1回（再接続なし）、Discordから状態を観測して離脱を確認し、未確認なら成功扱いにしません。

- Gatewayの準備完了後と無音参加の直前に、Botが所属するサーバーが指定の1つだけで、利用可能であることを確認します。準備未完了・不明・別サーバーへの所属があれば参加しません。
- 権限は対象VCの View Channel / Connect のみ。Administratorは拒否し、Speak・投稿・Message Content・Membersの特権Intentは不要です。
- 普通のDiscord VCには[公式のDAVE対応要件](https://support.discord.com/hc/en-us/articles/38749827197591-A-V-E2EE-Enforcement-for-Non-Stage-Voice-Calls)があります。後で実機試験が承認されたときだけ、隔離したPython環境に、互換候補の [discord.py 2.7.1のvoice extra](https://pypi.org/project/discord.py/2.7.1/) と [davey 0.1.6](https://pypi.org/project/davey/0.1.6/)を用意します。davey 0.2は[互換性のないAPI変更](https://github.com/Snazzah/davey/wiki/Migrating-to-0.2.0)を含むため自動選択しません。FFmpegは不要。依存取得・本組み合わせの実接続はこのPRでは未実施です。
- Bot Tokenは既存の環境変数プロバイダーに安全な経路で渡します。チャットやコマンド引数、履歴へは書きません。専用Bot・非公開・無人または許可された参加者のみであることの確認は実行者が行います。専用VCを確認せずに実行したり、再接続や非暗号化へのフォールバックを加えたりしません。

後日、これを別途承認された場合だけ実行します。

```sh
python -m apps.controller.discord_voice_smoke --confirm-private-voice-test --bot-id BOT_ID --guild-id TEST_GUILD_ID --channel-id TEST_CHANNEL_ID
```

この実装で確認するのは **接続と離脱** のみ。DAVE音声受信、話者同意、ASR、実際の自動退出・再接続は別要件です。標準ライブラリのスタブ検査は `python -m unittest discover -s tests -p 'test_discord_voice_smoke.py'`。
