# Mogu Transcript

**Windowsで開発を再開**　mainで `git pull --ff-only` を実行し、`windows\Start-Fugu.cmd` を開きます。[初回準備と引継ぎ](docs/windows-resume.md)

**利用・配布対象は Windows 11 のみです。** Teams会議や対面での英会話で、左に英語原文、右に日本語訳を表示し、相手が話している間に要点をつかめる字幕アプリを開発します。

Windows と Mac で同じ GitHub リポジトリを使います。Mac は開発と補助検証に使い、製品の動作・性能と配布可否は Windows 11 実機で判断します。

**Windows 11向けの字幕画面を試作しています。** このリポジトリには比較用の模擬音声、正解の要点、画面観測データと試験用ツールが入っています。Nanoの英語認識と、ローカル英日翻訳を組み合わせた処理を測定できます。Windowsの再生音・マイク入力を試験実装しました。実機確認と翻訳モデルの本採用は未完了です。

[オフライン試験キットの準備・30問の評価・入力設定](docs/offline.md)を参照してください。通常起動では音声を取得しません。音声入力版には[会議字幕のローカル保存](windows/README.md#会議の字幕をテキストで残す)があります。自動保存は初期オフです。

## Windows 11 で字幕を試す

**[Windows 11 実機検証ガイド](docs/windows11-test.md)** に、起動、合成音声、機器別テスト、保存、判定基準、報告用の記入欄をまとめています。

ブラウザーで操作感を再現する場合は、リポジトリ直下で `python -m tools.build_preview` を実行し、`outputs/ux/Mogu-UX.html` を開きます。Before と Compact で行間を比較できます。Settings の保存設定はブラウザー内のデモ専用です。End で教材をダウンロードできます。実際の認識や Windows の最前面表示は実機で確認します。

[字幕プレビューの説明](windows/README.md)を参照し、`windows/Start.cmd` を開きます。既存の合成音声試験の記録を読み、原文と訳を時刻順に表示します。通信・録音は行いません。

別の[翻訳試験](docs/translation.md)の記録から確認用データを作成する場合は、以下を実行します。既存ファイルは上書きしません。

```powershell
python -m tools.captions outputs/windows-parallel.jsonl outputs/preview.json
powershell.exe -NoProfile -STA -File windows/Preview.ps1 -DataFile outputs/preview.json
```

## 資料

- [Qwen3.5 2BとFuguMTの比較・再現方法](docs/qwen35.md)

- [FuguMTの追加試験と金額変換の検証](docs/fugu.md)

- [ローカル翻訳3モデルの採否と測定結果](docs/offline-results.md)

- [逐次認識と英日翻訳の測定手順](docs/translation.md)
- [英日翻訳の比較結果と残る課題](docs/translation-mac.md)
- [Nanoの導入と測定手順](docs/nano.md)
- [Macでの補助測定結果](docs/nano-mac.md)
- [実装計画と評価基準](docs/plan.md)
- [SuperInternでの実機試験](docs/live-test.md)
- [画面観測の時系列](fixtures/SuperIntern_observations.csv)

## 試験音声

| 試験 | 音声 | 照合表 | 注目する点 |
|---|---|---|---|
| 短文 | [38.5秒](fixtures/EN_caption_test.wav) | [10発話](fixtures/EN_caption_reference.csv) | 15台から50台への訂正、出荷日と到着日の区別 |
| 長文 | [45.9秒](fixtures/EN_long_test.wav) | [6発話](fixtures/EN_long_reference.csv) | 出荷条件、税抜単価、追加費用なしの条件がいつ伝わるか |

Microsoft Zira Desktopで作成した架空の取引に関する合成音声です。実際の会議は含みません。

## 使い方

Python 3.11以上の標準ライブラリだけでデータを検査できます。NumPyがない場合、波形を使うNano用テストはスキップします。リポジトリ直下で実行します。

```sh
python -m unittest discover -s tests -v
```

Windowsで以下を実行すると音声を再生します。録音や外部送信は行いません。PCの音量を事前に確認してください。

```sh
python tools/play.py caption
python tools/play.py long
python tools/play.py correction
```

correction は短文の冒頭12秒間です。表示時刻は再生要求を基準とし、デバイスの出力遅延を含みます。
