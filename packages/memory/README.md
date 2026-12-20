# memory

ここには memory のローカル実装を配置します。

## SQLiteの合成復旧テスト

`python -m unittest discover -s tests -p test_memory_store.py` で実行します。
コミット済みの合成FTS5データをSQLiteのバックアップAPIで取得し、元ファイルの
FTS5テーブルが欠けた状態で起動を拒否することと、別ファイルへの復元後に
スキーマ識別子と検索結果が戻ることを確認します。実ユーザーのファイルは
使用せず、バックアップや復元の製品機能を有効にはしません。
