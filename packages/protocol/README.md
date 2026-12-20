# Worker 基本契約（候補）
UTF-8 JSON の小さなヘッダーだけを公開します。現時点では接続・実処理・配信なし。
- `protocol`: `"1.0"`。他版は `incompatible_protocol`。互換性ポリシーは通信 PoC 後に決定します。
- `task_id`: Controller が割り当てる標準小文字ハイフン形式 UUID。再試行で同じ ID を再利用します（重複排除は未実装）。
- `kind`: `asr` または `llm`。音声・文章・認証値はヘッダーに含めません。
- エラー識別子は `invalid_envelope`、`incompatible_protocol` と実行側候補の `task_unavailable`、`task_timeout`。生の入力や例外詳細は返しません。

オフラインの契約テストは ASR・LLM の往復、再試行時の同一 ID、2048 バイトの上限、未知・重複フィールドや非正規 UUID の拒否を確認します。送信側でも UUID と TaskKind 以外は `invalid_envelope` として拒否します。実通信、他言語クライアント、重複排除は未検証です。
