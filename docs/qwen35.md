# Qwen3.5 2Bを英日字幕に使うか

**現在の構成では採用しません。** 英文を直接入力しても、送料の有無、発送と発注、日時の制約が変わりました。比較先のFuguMTも「200超」を「200以上」とするため製品への採用は保留です。

## 試験条件

MacBook Pro M1 Pro、16 GiB、macOS 27.3 arm64、Python 3.11.18、CPU 4スレッド、推論プロセスのネットワークを禁止。各モデルを別プロセスで交互に2回ずつ実行しました。各回とも新規30問、既存16件の順です。モデル読込は時間から除外し初回推論は含めました。取得完了前に開始して読込に失敗した1回は集計外です。

- qwen35 は[汎用Qwen3.5-2B](https://huggingface.co/Qwen/Qwen3.5-2B)の[Unsloth Q4_K_M版](https://huggingface.co/unsloth/Qwen3.5-2B-GGUF/tree/f6d5376be1edb4d416d56da11e5397a961aca8ae)。llama-cpp-python 0.3.19、思考出力なし、貪欲復号。VoiceInkの整形用重みを使用していません。
- fugu-prices は [FuguMT](fugu.md) の金額変換あり、INT8、探索幅4です。比較対象は各設定で動作する翻訳処理全体です。

|順|構成|30問中央値 / P95（秒）|16件中央値 / P95（秒）|プロセス最大RSS（MiB）|負荷平均 開始 → 終了（1/5/15分）|
|---|---|---|---|---:|---|
|1|FuguMT|0.069 / 0.088|0.053 / 0.341|258|5.59/4.56/4.36 → 6.18/4.70/4.41|
|2|Qwen|0.673 / 0.824|0.597 / 2.101|2769|6.47/4.83/4.46 → 6.63/5.08/4.57|
|3|FuguMT|0.072 / 0.104|0.055 / 0.380|261|6.63/5.08/4.57 → 6.63/5.08/4.57|
|4|Qwen|0.669 / 0.821|0.609 / 2.076|2801|6.63/5.08/4.57 → 7.85/5.57/4.77|

各モデルとも2回の出力46件がすべて一致。新規30問ではどちらも翻訳単体で2秒以内でした。音声取得、認識待ち、画面描画は含まず、Windows 11の合否は未判定です。

## 判断を変える誤訳

|番号|必要な意味|Qwenの訳での問題|
|---|---|---|
|7|火曜発送|火曜発注|
|10|早くても土曜朝|土曜朝までに|
|14|3,200円、送料別|送料込み|
|28|200個を超える場合|200個以上|
|29|閉港時は空輸、それ以外は鉄道|閉港したら鉄道|
|35|月曜日まで届かない|木曜日まで届かない|

34番ではQwenが出荷日と納期を区別し、FuguMTは両方を配送日としました。重大な反例があるため採用を見送る判定であり、全問の人手採点や他の量子化方式の評価はしていません。

## 再現方法

[オフラインの準備](offline.md)ではStageとOfflineの双方に `-Model qwen35` を指定します。既存環境への追加は準備機で `python -m tools.translate --download --model qwen35` を実行して models/qwen35 を移します。再実行時は出力名を変更します。

```powershell
python -m tools.business --models qwen35 --threads 4 --output outputs/q35.jsonl
python -m tools.business --models fugu-prices --threads 4 --beam 4 --output outputs/fugu4.jsonl
python -m tools.translate --model qwen35 --runs 0 --output outputs/q35-nano.jsonl
powershell.exe -NoProfile -STA -File windows/Preview.ps1 -Source correction -Model qwen35
```

## Nanoとの接続確認

合成音声16区間をNanoで再認識し、正解文と認識文を別々にQwenへ入力しました。Nanoは短文2のFridayと短文5のMondayを正しく認識しましたが、どちらの入力でもQwenはそれぞれ土曜日、木曜日と訳しました。短文3では訂正後の数量が不明瞭な二重否定になりました。長文3の税抜単価120ドルは維持しました。この試験は1周で、開始負荷7.85/5.57/4.77、終了負荷7.37/5.72/4.86です。
