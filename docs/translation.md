# 英日翻訳と長文の逐次認識

この試験はCPUで合成音声と英文を処理する。マイク、スピーカー、会議、翻訳APIを使わない。試験音声には数字、否定、条件の聞き違いを検出するための架空の取引が含まれる。出力を業務判断には使わない。

## Windows 11 x64 での再現

[Nanoの手順](nano.md)で Python 3.11 の仮想環境とモデルを準備した後、リポジトリ直下で以下を実行する。依存パッケージと翻訳モデルの取得には通信が必要。

```powershell
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -r requirements-translation.txt
& $py -m tools.translate --download
& $py -m unittest discover -s tests -v
& $py -m tools.translate --asr-only --runs 3 --output outputs/windows-rolling.jsonl
& $py -m tools.translate --output outputs/windows-serial.jsonl
& $py -m tools.translate --parallel --output outputs/windows-parallel.jsonl
& $py -X utf8 -m tools.translation_report outputs/windows-parallel.jsonl
```

出力名は毎回変える。レポートの入力は各回のJSONLに差し替えられる。末尾に complete がない記録は集計を拒否する。機種名と電源・負荷条件は別途記録する。

## Macでの補助試験

```sh
uv pip install -r requirements-translation.txt
.venv/bin/python -m tools.translate --download
.venv/bin/python -m unittest discover -s tests -v
sandbox-exec -p '(version 1)(allow default)(deny network*)' .venv/bin/python -m tools.translate --asr-only --runs 3 --output outputs/rolling.jsonl
sandbox-exec -p '(version 1)(allow default)(deny network*)' .venv/bin/python -m tools.translate --output outputs/translation.jsonl
sandbox-exec -p '(version 1)(allow default)(deny network*)' .venv/bin/python -m tools.translate --parallel --output outputs/parallel.jsonl
.venv/bin/python -m tools.translation_report outputs/parallel.jsonl > outputs/parallel.md
```

## 比較条件

- [Helsinki-NLP/opus-mt-en-jap](https://huggingface.co/Helsinki-NLP/opus-mt-en-jap) の辞書・設定は a863894c、重みは同リポジトリの[変換提案](https://huggingface.co/Helsinki-NLP/opus-mt-en-jap/discussions/2)の 26a3b395。main の旧形式の重みは PyTorch 2.16.0 の weights_only 読み込みで失敗した。Safetensors版のハッシュを確認し、CTranslate2に変換する。標準配布版との出力同一性は未確認。
- [M2M100 418M のCTranslate2変換版](https://huggingface.co/jncraton/m2m100_418M-ct2-int8) は 7c1b2620。英語を入力し、日本語の言語トークンを指定する。いずれもCPU INT8、4スレッド、ビーム幅1、出力上限192トークン。モデル本体はGit対象外。配布前には各変換版を含めた利用条件の確認が必要。
- 各モデルに正解英文16件と、同じ16区間を個別に認識したNano英文を入力する。初回を含む。--runs 0 でこの比較だけを実行できる。--beam 4 で探索幅を変更できる。
- 実時間試験はM2M100のみ。訂正、短文、長文の順で、音声先頭の無音を保持。正解表は試験後の採点に使う。英語が直前と同じなら発話内で訳を再利用する。初訳は初の非空暫定訳の生成完了。表示遅延や意味の正しさは含まない。正解区間と検出発話の対応、平均CPU、単語誤り率は[Nanoの測定定義](nano.md)に従う。
- 直列では翻訳を待って次の英語認識に進む。--parallel では翻訳専用スレッドを1本使う。実行前の古い暫定訳は同じ発話の更新があれば取り消し、確定要求を残す。生成完了時刻とログへの書込時刻は異なる。発話・更新番号を記録する。画面側の古い訳の破棄は別工程。
- --asr-only は長文のみで翻訳を省く。最初の要求は有音開始から0.8秒後、以後0.8秒間隔。無音が0.2秒以上なら暫定要求を見送り、0.6秒で確定する。確定時も直近6秒を認識する。窓が進んだら、新しい窓の先頭付近と前回英文の末尾28語で、一意に一致する連続4語を探す。前半を残し、途中の語と末尾を更新する。接続できない場合は発話全体を再認識する。
- 同じ表現の反復、極端に遅い発話、雑音、複数話者は未検証。一度保持した先頭の誤りを後から直せない場合がある。窓の接続は試験用であり、単語時刻との照合は未実装。
