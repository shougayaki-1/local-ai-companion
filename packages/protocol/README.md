# Worker 基本契約（候補）
UTF-8 JSON の小さなヘッダーだけを公開します。現時点では接続・実処理・配信なし。
- `protocol`: `"1.0"`。他版は `incompatible_protocol`。互換性ポリシーは通信 PoC 後に決定します。
- `task_id`: Controller が割り当てる標準小文字ハイフン形式 UUID。再試行で同じ ID を再利用します（重複排除は未実装）。
- `kind`: `asr` または `llm`。音声・文章・認証値はヘッダーに含めません。
- エラー識別子は `invalid_envelope`、`incompatible_protocol` と実行側候補の `task_unavailable`、`task_timeout`。生の入力や例外詳細は返しません。
