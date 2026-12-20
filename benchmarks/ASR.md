# ASR比較の実行

対象: [Issue #4](https://github.com/shougayaki-1/local-ai-companion/issues/4)。
Discordにもマイクにも接続しません。標準ライブラリだけで、合成の無音を使って計測器を確認できます。これは認識精度・GPU性能の測定ではありません。

```sh
python -m packages.speech.benchmark --engine stub --synthetic
```

実比較には、本人が許可した同一の日本語WAV（16 kHz、モノラル、16-bit PCM、60秒以内）、必要ならそのUTF-8正解テキスト、信頼できる**インストール済み**のASRパッケージと、**手元にある**変換済み重みを用意します。以下の2実行は個別のPythonプロセスで行います。音声・正解文・モデルはリポジトリに置かないでください。

```sh
# Mac / Apple Silicon: mlx_whisper（config.json + MLX変換済み重み）
python -m packages.speech.benchmark --engine mlx --model-dir /path/to/mlx-model --wav speech.wav --reference expected.txt

# Windows: faster_whisper（config.json + model.bin + tokenizer.json）
python -m packages.speech.benchmark --engine faster --device cuda --model-dir C:/models/whisper --wav speech.wav --reference expected.txt
```

fasterのCPU比較には `--device cpu`。任意のエンジンや子コマンドを起動する機能はありません。モデル名の自動解決や取得はせず、ローカルモデル一式がなければ終了します。外部パッケージ自体を隔離する機能はないため、厳密なオフライン実機試験では端末の通信も遮断します。Windows の CUDA では対応するローカル環境が別途必要です。各環境のモデル版・精度形式（CPU float32 / CUDA float16、MLX はモデル形式に依存）・機種を記録して比較してください。

- 初回結果までの時間はエンジン初期化と最初の全区間推論の和です。通常の中央値・P95には全区間推論のみが含まれ、初回を除外していません。
- RTF（実時間比）は推論時間 ÷ 音声尺。1未満が実時間より速い目安です。
- メモリは単一プロセスのピーク常駐量で、GPU VRAM単独ではありません。非対応OSでは `null`。
- CERはUnicode NFKC・casefold・空白と句読点を除いた文字誤り率。挿入が多い場合は100%を超えます。正解文を渡さなければ `null`。JSONには文字起こしやファイルパスを含めません。
- 短い単一クリップのP95は安定した性能値ではありません。現段階で Mac/Windows 実モデルの性能・精度比較は未検証です。

実装が前提とする公開インターフェース: [MLX Whisper](https://github.com/ml-explore/mlx-examples/tree/main/whisper)、[faster-whisper](https://github.com/SYSTRAN/faster-whisper)。
