# Ollama ローカル基準計測

対象は #5 のローカル推論部分。既に起動している Ollama と、インストール済みのモデルだけを対象にする。このコード自体はサービスを起動したり、モデルを取得したりしない。

```sh
python -m apps.worker.ollama_benchmark health
python -m apps.worker.ollama_benchmark benchmark --model MODEL --repeat 3
python -m apps.worker.ollama_benchmark benchmark --model REPLY_MODEL --decision-model DECISION_MODEL --repeat 3
python -m unittest discover -s tests -p test_ollama.py
```

単一／役割分担の両モードとも固定の短い合成プロンプトを使い、応答本文をログに出さない。各役割の総時間中央値、Ollama が返す生成速度、試行ごとのモデルロード時間を記録。ロード時間は常駐状態を直接取得した値ではない。非ストリーミングのため初回トークン時刻は測らない。比較時はモデル・端末・試行回数・常駐条件を揃える。

接続先は数値ループバック（既定値 127.0.0.1、IPv6は ::1）のみ、既定ポート11434。プロキシやリダイレクトは使わず、I/Oのタイムアウトとリクエスト／レスポンス上限を設定する。Workerの公開、LAN・認証・実環境分散、モデル常駐の確定は別工程。テストは注入した合成応答のみなので、実機でのモデル性能はこの PR では未測定。

Muse Glimmer 1.5 で短い返答を試す場合は `--model muse-glimmer-1.5:latest` を指定します。クライアントはこのモデルにだけ `think: false` を送り、内部思考を返答に使わず、空の返答は失敗とします。
