# Windows 11 オフライン試験手順

業務利用前の開発用キットです。翻訳は数量・条件を逆に訳す場合があります。合成教材だけで試験し、契約・発注の判断には使わないでください。クラウド翻訳への切替はありません。

以下は既定のQwen構成です。別候補の[FuguMTと金額変換の選択手順](fugu.md)も用意しています。

## 事前準備

Windows 11 x64、CPython 3.11 x64（pyランチャー、venv、pip付き）を使います。PowerShellで展開先のルートに移動します。組織の実行制限を守ってください。

1. ネット接続可能な準備用Windows PCで、新規展開したディレクトリから `powershell.exe -NoProfile -File .\Setup.ps1 -Mode Stage` を実行します。PyPI、GitHubのllama-cpp-python配布物、Hugging Faceにアクセスします。wheelhouseに依存パッケージと照合表、modelsにNanoとQwenを置きます。会議音声やファイルは送信しません。
2. オフライン試験機には同じキットと、信頼できる準備機で作成したwheelhouseおよびmodelsを配置します。.venvは移さず、モデルの .cache は不要です。組織外へ再配布する前に各依存物のライセンスを確認します。
3. ネットを切断し、`powershell.exe -NoProfile -File .\Setup.ps1 -Mode Offline` を実行します。ローカルのwheelをSHA-256で照合して導入し、モデル本体のハッシュと単体試験を確認します。欠損時は準備機のコピーを確認します。自動ダウンロードは行いません。

比較用のOPUS-MTとM2M100は任意です。必要な場合は準備機で[従来の手順](translation.md)の `python -m tools.translate --download` も実行します。Qwenのみの環境では下記の --models qwen を維持します。

## 試験順

```powershell
$py = ".\.venv\Scripts\python.exe"
& $py -m tools.business --models qwen --threads 4 --output outputs\text.jsonl
& $py -X utf8 -m tools.business_report outputs\text.jsonl
powershell.exe -NoProfile -STA -File windows\Preview.ps1 -SmokeTest
powershell.exe -NoProfile -STA -File windows\Preview.ps1 -Source correction -Model qwen
```

最初の試験は新規30問と既存16件の英文だけを渡します。3モデル比較では `--models qwen opus m2m` を指定します。人が要点を照合し、重大な誤訳・欠落が1件でもあれば業務利用候補から外します。番号・要点・正解はモデルへ渡しません。出力名は試験ごとに変更します。読込時間と各翻訳時間を分け、初回も集計します。完了記録のない結果は集計しません。

上記最後のコマンドは12秒の合成音声を実時間で流す接続試験です。試験結果を製品の採用根拠にはしません。caption または long で別の教材を選べます。通常のStart.cmdは記録再生のみです。別途、正解英文・認識英文・逐次処理をまとめて測る場合は `python -m tools.translate --model qwen --parallel --output outputs\replay.jsonl` を使います。指定省略時は従来の2モデルを比較し、逐次試験はM2M100です。

## 実機入力

```powershell
& $py -m tools.live list
```

表示された機器種別と番号を確認します。以下の番号は例です。Teamsでは再生先を合わせます。ループバックには同じ機器の通知音も入ります。対面ではマイクのアクセス許可が必要です。音声取得は明示的に開始した試験だけで行います。

```powershell
powershell.exe -NoProfile -STA -File windows\Preview.ps1 -Source teams -Device 12 -Model qwen
powershell.exe -NoProfile -STA -File windows\Preview.ps1 -Source mic -Device 3 -Model qwen
```

入力名（全体はツールチップ）とピーク値を確認し、赤い停止ボタンで終了します。切替時は閉じて別の機器を指定し直します。切断や処理待ちの上限到達時には入力を停止します。無音が続く場合は再生先とOSの権限も確認します。入力は100 msごとにモノラル化して既存教材と同じ22.05 kHzに合わせ、Nanoの手前で16 kHzにします。通常は無音600 ms、未完の条件などを認識した場合は無音1秒で分割します。発話上限は30秒です。暫定認識は800 msごとに行い、短い発話や未認識の語尾には無音200 msで追加します。[区切りの試験と制約](pause.md)も参照してください。ライブ試作では発話先頭から再認識します。ベンチマークの末尾6秒接続とは別の処理です。試験用画面は直近150行を保持します。音声はメモリ内で処理し、字幕を親子間の標準出力パイプで受け渡します。自動保存を有効にした場合や終了時に保存を選んだ場合は、表示上限を超えた分も含めてテキストが端末に残ります。実入力時は標準出力をファイルにリダイレクトしないでください。

## 30問の評価

```powershell
& $py -m tools.acceptance template teams.csv
powershell.exe -NoProfile -File .\Speak-Test.ps1 -Number 1
& $py -m tools.acceptance score teams.csv
```

読み上げにはWindowsにインストール済みの米国英語音声を使います。1～30番を各1回、前の発話の終了を確認して流します。Teams通話試験では相手側から、対面試験では別端末のスピーカーから再生します。画面だけを見る回答者3人には正解表を見せません。各モードで別の評価票を使用します。

- first_s は実際の発話開始から最初の空でない日本語の画面表示まで、end_s は発話終了から最終訳表示までの秒数。updates_s は同一発話内の日本語表示更新間隔をセミコロン区切りで記録します。未表示は NA とし、未計測欄は空白のままにして集計しません。
- critical、mismatch、overwrite は重大な誤訳や欠落、対訳の取り違え、確定訳の上書きがあれば1、なければ0。A、B、Cはそれぞれ発話終了前の要点の正答を1、それ以外を0とします。正解要点は fixtures/business.tsv です。
- pass_sheet は評価票の基準のみです。さらに各モードで3時間の連続稼働、機器切断・再起動、表示倍率100%と150%、初回起動、オフライン状態での外部通信の有無を確認してください。試験機のCPU、RAM、負荷、OS、モデル、電源設定を記録します。

## 字幕保存の確認

[保存の設定と制限](../windows/README.md#会議の字幕をテキストで残す)を確認し、合成音声の correction で以下を試します。試験用のWindowsユーザーを使い、実会議の音声は使用しません。

1. 初期オフで試験終了後に閉じ、「いいえ」で記録が作られないことを確認します。再度起動し、「はい」で発話3件の原文、訳、経過時間を確認します。
2. 「Settings」で自動保存をオンにして閉じます。再起動後もオンで、終了時に確認なしで別のファイルが作られることを確認します。
3. オフに戻して閉じ、「キャンセル」で字幕が残ることを確認します。再び閉じて「いいえ」を選びます。
