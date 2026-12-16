# Mogu Transcript

Windows向けの英日リアルタイム字幕アプリを開発するプロジェクトです。Teamsの相手の音声や対面での英語を、左に原文、右に日本語訳として表示し、相手の発話中に要点を読めることを目指します。

**現在は試作前の評価段階です。** このリポジトリには比較用の模擬音声、正解の要点、画面観測データと試験用ツールが入っています。翻訳アプリ本体とNanoの実測結果はまだありません。

## 資料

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

Python 3.11以上の標準ライブラリだけでデータを検査できます。リポジトリ直下で実行します。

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
