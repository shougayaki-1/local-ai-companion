# SQLite / FTS5 初期化

[Issue #8](https://github.com/shougayaki-1/local-ai-companion/issues/8) の土台。Controller向け。起動時には未接続で、モジュールを読み込むだけではファイルを作りません。
`packages.memory.store.open_store()` の既定はインメモリ。開発者が絶対・相対のローカル `Path` を明示した場合に限り、SQLiteファイルを開きます。呼び出し側で接続を閉じてください。

- 空DBにFTS5の空の索引を作成し、専用 `application_id` と `user_version=1` を同じトランザクションで記録します。途中で失敗すればロールバックされ、同じ空DBで再試行できます。
- 既存の別アプリDBと未対応バージョンは、上書き・自動降格せずに停止します。パッケージ追加や別DBへの代替は行いません。ローカルPythonのSQLiteにFTS5が必要です。
- 空のコンテンツレス索引は接続/移行検証用です。会話や秘密情報の書き込みAPI、保持期間・削除、同意・権限、検索API、日本語トークナイズ、実データのバックアップ復旧は未実装です。コンテンツレスでも語が索引に残るため、これらが決まるまでは実会話を投入しないでください。

```sh
python3 -m unittest discover -s tests -p 'test_memory_store.py'
```
