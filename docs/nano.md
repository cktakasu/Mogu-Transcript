# Cohere Transcribe 2 Nano の英語認識試験

Windows 11 x64 を評価対象にする。下記はリポジトリ直下で実行する。合成WAVだけを読み、再生・録音・翻訳は行わない。ネットワークが必要なのはPython環境の準備とモデル取得まで。

## Windows 11（PowerShell）

Python 3.11 x64 を使う。仮想環境の有効化やPowerShellの実行ポリシー変更は不要。

```powershell
py -3.11 -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -r requirements-nano.txt
& $py -m tools.nano --download
& $py -m unittest discover -s tests -v
& $py -m tools.nano --output outputs/windows.jsonl
& $py -X utf8 -m tools.nano_report outputs/windows.jsonl
& $py -m tools.nano --batch-only --runs 1 --output outputs/windows-reload.jsonl
```

## Mac（補助検証）

```sh
uv venv --python 3.11
uv pip install -r requirements-nano.txt
.venv/bin/python -m tools.nano --download
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m tools.nano
.venv/bin/python -m tools.nano_report outputs/nano.jsonl > outputs/nano.md
sandbox-exec -p '(version 1)(allow default)(deny network*)' .venv/bin/python -m tools.nano --batch-only --runs 1 --output outputs/offline-2.jsonl
```

[配布元](https://huggingface.co/CohereLabs/cohere-transcribe-2.0-nano/tree/d99838e261282b5198596c33d7a106ca66230ff0) の Apache 2.0 版を models/nano に配置し、重みのSHA-256を照合する。測定コマンドは Hugging Face のオフラインモードとローカル限定読み込みを使う。モデルと outputs はGit対象外。再測定時は --output で新しいファイル名を指定する。完了時に末尾に complete が入る。実行中はJSONLに逐次記録する。

## 測定の読み方

- CPU、float32、英語固定、verbatim、PyTorchの演算4スレッド（--threads で変更可）、演算間1スレッド。読込時間はprocessorとモデルの生成。依存のimport、取得、重みのハッシュ検証は含まない。OSのファイルキャッシュは消去しない。
- 先頭無音を保持した訂正12秒、短文、長文の順に初回1周と追加3周を一括処理する。プロセスの最初の推論は訂正のみ。実時間比は処理秒÷音声秒。一括の後、正解CSVの16区間も個別に認識する。訂正は短文の最初の3区間と重複する。
- 実時間入力は3周。22,050 Hz・16 bit・モノラルの波形から20 msごとにピーク振幅が最大振幅の1%以上なら有音とする。要求時刻は先に算出し、単調時計で当該時刻まで待つ。発話開始の0.2秒前から保持し、開始0.8秒後、以後0.5秒ごとに直近最大6秒を認識する。各要求で入力を切った後に16 kHzへ変換し、未来の波形が混ざるのを防ぐ。処理秒は変換から英文復号まで。待ちは入力末尾の予定時刻から処理開始までで、タイマーの遅れも含む。
- 推論は直列。遅れた暫定要求を最新にまとめ、無音0.6秒または末尾で確定する。確定時は発話全体を再認識する。6秒窓の結果を単純連結しない。長い発話の確定処理の負荷や、窓から落ちる語は別途確認する。連続会話用の安定した語の保持は今後の課題。
- CSVは評価にだけ使う。発話の入力区間と重なる正解区間の先頭から初の非空暫定まで、末尾から確定までを計算する。短文6・7は間が0.325秒なので一発話となる。最初の断片だけで意味を判断できるとは限らない。平均CPUはプロセスCPU秒÷実時間で1コアが100%。P95は昇順で件数の95%を切り上げた順位。最大RSSはプロセス全体の値。
- WERは大文字小文字と句読点を無視し、英字列・数字列・ドル記号を単位に編集距離を正解長で割る。数詞統一では fifteen、fifty、one hundred and twenty を数字にし、$120 等を 120 dollars 等に展開する。否定や通貨の欠落は残す。文の切り方、暫定の誤認、意味の正しさは別に点検する。
