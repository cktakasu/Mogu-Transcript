# FuguMTのオフライン試験

**判定は試験継続、業務採用は保留です。** [stakaの英日モデル](https://huggingface.co/staka/fugumt-en-ja)を[jkawamotoがCTranslate2向けに変換した版](https://huggingface.co/jkawamoto/fugumt-en-ja-ct2/tree/5bdad25200fcf251bbf019a6ee613002df52869b)を使用しました。モデルカードの表示はCC BY-SA 4.0です。試験キットにはモデルを含めません。取得した5ファイルのSHA-256を推論前に照合します。

## Windows 11での再現

[試験機の準備手順](offline.md)に従い、次の1行目は接続可能な準備機、2行目以降はファイルを移したオフライン機で実行します。既存キットの .venv はコピーしません。すでにNanoと依存物を準備した環境では、準備機で `python -m tools.translate --model fugu --download` を実行し、models/fugu を試験機に追加できます。

```powershell
powershell.exe -NoProfile -File .\Setup.ps1 -Mode Stage -Model fugu-prices
powershell.exe -NoProfile -File .\Setup.ps1 -Mode Offline -Model fugu-prices
$py = ".\.venv\Scripts\python.exe"
& $py -m tools.business --models fugu fugu-prices --threads 1 --beam 4 --output outputs\fugu.jsonl
& $py -X utf8 -m tools.business_report outputs\fugu.jsonl
& $py -m tools.translate --model fugu-prices --beam 4 --runs 0 --output outputs\nano-fugu.jsonl
powershell.exe -NoProfile -STA -File windows\Preview.ps1 -Source correction -Model fugu-prices
```

fugu はそのまま翻訳します。fugu-prices はドル、ユーロ、ポンド、円の直前にある英語の整数表現を0〜999の範囲で数字に変えてから翻訳します。英語欄は元の文字列を維持し、日本語出力を自動訂正しません。ライブ試作では両設定とも探索幅4です。未確定の文末が一部の序数の場合は訳を待ちます。実際に順序を述べる場合も表示が遅れることがあります。

## 測定結果

補助環境はmacOS arm64、CPU INT8、1スレッド、ネットワーク禁止。各条件で独立30問と既存16件を順に2回翻訳しました。各条件とも2回の日本語出力46件が一致しました。表は新規30問の翻訳処理単独の秒数です。負荷平均は1分、5分、15分の順です。

|条件・周|中央値|P95|開始負荷|終了負荷|
|---|---:|---:|---|---|
|探索幅1・1|0.047|0.058|6.56/8.37/10.75|6.56/8.37/10.75|
|探索幅1・2|0.046|0.059|6.35/8.30/10.71|6.35/8.30/10.71|
|探索幅4・1|0.056|0.083|6.56/8.37/10.75|6.35/8.30/10.71|
|探索幅4・2|0.056|0.075|6.35/8.30/10.71|6.08/8.21/10.67|
|探索幅4＋金額変換・1|0.053|0.070|7.76/8.34/10.61|7.54/8.29/10.58|
|探索幅4＋金額変換・2|0.060|0.080|7.54/8.29/10.58|7.54/8.29/10.58|

- 探索幅4で入力変換の有無による差は37番と43番のみでした。前者の100ドル／20ドル、後者の100ドルがともに120ドルになりました。処理時間の改善は判定しません。
- 3番は減少幅を変更前の個数に、10番は「早くても」を「までに」、28番は「200超」を「200以上」に誤訳しました。34番は出荷日と納品日を同じ「配送日」にしました。警告を追加しても正訳の保証にはなりません。
- 正解英文とNano認識文の16対も別途比較しました。英語の数量訂正は両方で15を否定し50に訂正しました。Windowsでの実測・理解度試験は未実施です。
- 12秒の合成音声を tools.live correction --model fugu-prices --threads 1 に実時間で入力しました。変更前の2回は「We can ship fifth.」から「5回目」と暫定訳が出ました。変更後の2回はこの断片を「認識中」とし、次に15、別発話で訂正後の50を表示する字幕イベントを確認しました。対応する負荷は変更前 7.11/8.13/10.40 → 6.29/7.90/10.28 → 5.74/7.71/10.17、変更後 5.52/7.63/10.13 → 5.03/7.42/10.01 → 5.54/7.37/9.93 です。WPF描画は含みません。
