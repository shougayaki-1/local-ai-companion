# ローカル設定と認証情報

`packages.security.config.load_config(path)` は指定した UTF-8 JSON だけを読む。空オブジェクト `{}` は初期値を使う。わからない項目・重複項目・型や範囲の違反は受け付けない。秘密値や環境変数名をJSONへ書かない。

主な初期値: 手動参加、積極性50、待機30～180秒、返信100文字まで、短期40ターン、temperature 0.8、状況適応人格、自動分散、無人自動退出OFF、外部API無効。長期記憶は個別同意が必要。作業中のローカル接続先は数値ループバックのみ。

```json
{
  "proactive_level": 50,
  "decision_wait_min_seconds": 30,
  "decision_wait_max_seconds": 180,
  "bind_host": "127.0.0.1",
  "credential_provider": "os_store"
}
```

受け入れる設定キーは `bind_host`、`proactive_level`、`decision_wait_min_seconds`、`decision_wait_max_seconds`、`max_reply_chars`、`short_term_turns`、`temperature`、`persona`、`auto_leave_when_empty`、`distribution`、`credential_provider`。人格の識別子は `friend` / `assistant` / `humor` / `adaptive`、分散設定は `auto` / `manual`。このモジュールは設定を検査するだけで、分散接続・Discord接続・自動退出・記憶はいずれも実行しない。

既定の `os_store` は、固定の Discord 用スロットを読める資格情報プロバイダーの注入が必要。macOS Keychain / Windows Credential Manager の実装・互換性はまだ対象外で、プロバイダーが未接続なら失敗する。ローカル開発で明示的に `environment` を選んだ場合に限り、注入された環境マッピングから `LOCAL_AI_COMPANION_DISCORD_BOT_TOKEN` だけを読む。暗黙の代替・環境全体の出力はない。`DiscordToken` は文字列化時に値を隠し、Discord接続アダプターだけが明示的に値を取り出す。ログ・LLM・ネットワーク監視へ値を渡さない。

スモーク: `python -m unittest discover -s tests -p test_config.py`。合成値のみ。

手元の設定ファイルは `python -m apps.controller --validate-config settings.json` で事前確認できる。
設定値の表示、資格情報の取得、サービス起動は行わない。不正または読み取り不能なら終了コード1。
