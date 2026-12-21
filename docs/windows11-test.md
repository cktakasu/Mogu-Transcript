# Windows 11 実機検証ガイド

最初は **①画面 → ②準備 → ③合成音声と保存 → ④機器入力** の順で確認してください。⑤は精度や性能を判断するための追加試験です。初回は合成教材だけを使います。数量・否定・納期を逆に訳す場合があるため、実際の商談や発注判断には使わないでください。

| 起動方法 | 確認できること | 必要なもの |
| --- | --- | --- |
| `windows\Start.cmd` | 記録済み字幕の画面、操作、履歴 | Windows 11、Windows PowerShell 5.1 |
| `-Source correction` | 合成音声の認識、翻訳、設定、保存 | ②の準備 |
| `-Source teams` / `-Source mic` | PC再生音 / マイクの実入力 | ②の準備、入出力機器 |

## ① 画面を確認する

試験キットまたはGitHubのソースZIPを新しいフォルダーに展開します。**Setup.ps1、windows、tools が並ぶフォルダー**でエクスプローラーのアドレス欄に `powershell.exe` と入力して Enter を押します。以降はこの場所で実行します。管理者権限は不要です。組織の制限でスクリプトが起動できない場合は、管理者に確認してください。

```powershell
.\windows\Start.cmd
```

- [ ] Playで再生し、Pauseで停止する。赤い■で先頭に戻る。デモでは音は鳴らず、Settings の位置に Timeline が表示される。
- [ ] Demo · Orders で「15台から50台へ」の訂正と Review の警告が出る。教材に残された誤訳と、今回の実機が生成する訳を区別する。
- [ ] Demo · Terms で Timeline を開き終盤まで進む。A＋、A−、中央の境界線を操作しても同一発話の左右の行頭がそろい、文字が欠けない。
- [ ] 上にスクロールして過去の発話を読み返す。新着や列幅変更で末尾に戻らず、Latest または字幕欄の End キーで追従を再開する。
- [ ] Transparency の 0・50・100%で背景だけが変わる。Pin で最前面を切り替える。表示倍率100%と150%で、最小幅でも操作ボタンが隠れない。

閉じたら以下を順番に実行します。両方で `OK` が出ることを確認します。前者はWPF画面と152件の履歴、後者は一時フォルダーで保存処理を検査します。

```powershell
powershell.exe -NoProfile -STA -File .\windows\Preview.ps1 -SmokeTest
powershell.exe -NoProfile -File .\windows\Test-Meeting.ps1
```

## ② モデルと依存パッケージを準備する

Windows 11 x64、CPython 3.11 x64、py ランチャー、venv、pip が必要です。**ZIPとGitにはモデルを含めていません。** ここでは既定構成の Cohere Transcribe 2 Nano と Qwen を使います。翻訳モデルは評価中です。

**オンラインで準備するPC** で次を実行します。1行目はバージョンが3.11系で64ビットか確認するためのものです。Stage は依存物とモデルを取得し、照合とテストを実行します。既存の wheelhouse がある場合は別の新規展開先を使用します。

```powershell
py -3.11 -c "import sys, struct; print(sys.version, struct.calcsize('P') * 8)"
powershell.exe -NoProfile -File .\Setup.ps1 -Mode Stage -Model qwen
```

**オフラインの試験PC** には同じソース、準備済みの `wheelhouse` と `models` をルート直下に配置します。別PCの場合は `.venv` をコピーしません。同じPCならそのフォルダーで続行できます。ネットワークを切断して次を実行します。

```powershell
powershell.exe -NoProfile -File .\Setup.ps1 -Mode Offline -Model qwen
```

各工程で最後に `Ready for offline Windows smoke tests.` が出ることを確認します。失敗したら先に進まず、失敗した工程と最初のエラーを記録してください。依存物やモデルの欠損、照合不一致は準備用PCで再確認します。

## ③ 合成音声で認識・翻訳・保存を確認する

```powershell
powershell.exe -NoProfile -STA -File .\windows\Preview.ps1 -Source correction -Model qwen
```

- [ ] 約12秒の合成音声を内部で処理し、英語原文と日本語訳が表示される。最終的に Test complete になる。処理時間はPCに依存する。
- [ ] 3発話が順番に残る。金曜日の出荷、15台から50台への訂正を原文と訳で確認する。逆転や欠落は、アプリが動いていても品質不合格として記録する。
- [ ] 操作画面は英語、Settings 内の説明は日本語。新規ユーザーで自動保存が初期オフである。
- [ ] 終了時に保存しない選択で新規記録ができない。再度起動して保存を選び、経過時間・原文・日本語訳が1発話につき1件ある。
- [ ] Settings で自動保存をオンにして終了する。次回もオンで、通常終了ごとに別ファイルが作成される。オフに戻し、終了時にキャンセルすると入力停止後も字幕が残る。

保存先は Settings の「保存先を開く」または以下から確認します。テキストは平文で端末内に残ります。音声は保存しません。強制終了時の復旧には未対応です。

```powershell
Get-ChildItem -LiteralPath "$env:LOCALAPPDATA\Mogu Transcript\Meetings" -Filter '*.txt'
```

長文も同様に確認する場合は `-Source long` に変更します。

## ④ PC再生音とマイクを別々に確認する

```powershell
$py = ".\.venv\Scripts\python.exe"
& $py -m tools.live list
```

表示された **種別・機器番号・機器名** を控えます。以下の操作は一つずつ行い、赤い■で閉じてから切り替えます。実入力の標準出力や字幕本文をログに残さないでください。

**PC再生音** では、Windowsの既定の再生先と一致する teams の番号を選びます。通知音なども入るため、他のアプリの音は止めておきます。Teams通話に参加しなくてもオフラインで試せます。

```powershell
$device = Read-Host "teams device number"
powershell.exe -NoProfile -STA -File .\windows\Preview.ps1 -Source teams -Device $device -Model qwen
```

Waiting for audio が表示されたら、同じフォルダーで **別のPowerShell** を開いて次を実行します。インストール済みの米国英語の読み上げ音声を使います。利用できない場合はローカルの `fixtures\EN_caption_test.wav` を再生します。

```powershell
powershell.exe -NoProfile -File .\Speak-Test.ps1 -Number 1
```

**マイク** では Windows のマイクアクセス許可を確認し、mic の番号を指定します。別の端末から同じ教材を再生します。

```powershell
$device = Read-Host "mic device number"
powershell.exe -NoProfile -STA -File .\windows\Preview.ps1 -Source mic -Device $device -Model qwen
```

- [ ] 両方で機器名、音量の変化、英語の出現、日本語への更新、発話後の確定を順に確認する。
- [ ] 無反応なら機器番号を再取得し、再生先・マイク権限・ミュートを確認する。切断時の表示と再起動後の復帰も確認する。
- [ ] ネット切断中に動作することを確認する。外部への通信試行の有無は別途プロセス単位で観測し、観測できなければ未確認とする。

## ⑤ 性能と品質を測る

音声認識だけを測る場合は次を実行します。同名の結果は上書きしません。初回と再実行を分けて記録します。

```powershell
$py = ".\.venv\Scripts\python.exe"
$stamp = Get-Date -Format yyyyMMdd-HHmmss
$file = "outputs\nano-$stamp.jsonl"
& $py -m tools.nano --runs 3 --threads 4 --output $file
if ($LASTEXITCODE -eq 0) { & $py -X utf8 -m tools.nano_report $file }
```

[認識試験](nano.md)と[30問の評価方法](offline.md#30問の評価)に従い、入力ごとに別の評価票を作ります。初回の単独試験で評価者が足りない場合、未測定欄を推測で埋めません。

| 判定対象 | 評価票の合格基準 |
| --- | --- |
| 発話開始から初訳、発話終了から最終訳 | それぞれ30問中27問以上が2秒以内 |
| 更新間隔 | 中央値1秒以内 |
| 重大な誤訳・欠落、対訳の不一致、確定後の上書き | 各0件 |
| 発話終了前の要点理解 | 3人がそれぞれ30問中24問以上正答 |

評価票とは別に、各入力で3時間の連続使用、メモリ使用量の推移、機器切断後の復帰を記録します。実際のTeams通話はネットワークが必要なので、オフラインの再生音試験とは別の結果として扱います。

## 結果の記入欄

各項目を合格・不合格・未実施で記録してください。共有時は会議内容や個人情報を含めず、合成教材の番号で問題を示します。

```text
試験日 / コミットまたはZIP名
Windows 11 ビルド / CPU / RAM / 電源設定 / 表示倍率
モデル / スレッド数 / 起動時の負荷
① デモ / SmokeTest / Test-Meeting
② Stage / Offline
③ 合成音声 / 訳の正確さ / 手動保存 / 自動保存
④ PC再生音 / マイク / 切断・復帰 / 通信確認
⑤ 初回と再実行の結果 / 30問の評価 / 3時間の連続試験
問題の再現手順 / 期待した動作 / 実際の動作 / エラー
```

[字幕の工程別計測と初回の補助測定](latency.md)も参照してください。

[認識周期・先行翻訳・確定用モデルの比較と試験オプション](stream-trial.md)

[長文の認識範囲・翻訳再利用・処理待ちの検証](rolling.md)

### FuguMTで途中から訳を更新する

[逐次再翻訳の起動と比較](retranslate.md)の手順で `-Model fugu-prices` を準備し、Preview.ps1 に `-Retranslate` を指定します。
