# TranslateGemma 4B 英日字幕の追加検証

## 試験構成と再現方法

[Googleの原モデル](https://huggingface.co/google/translategemma-4b-it)を基にした [mradermacherのGGUF版](https://huggingface.co/mradermacher/translategemma-4b-it-GGUF/tree/d37868f759d2f817a43d28dd80cf9f982ffa62fd) の Q4_K_M を使用します。[Ollamaの4B版](https://ollama.com/library/translategemma:4b)はハッシュが一致しましたが、llama-cpp-python 0.3.19 で gemma3.attention.layer_norm_rms_epsilon が見つからず読込に失敗しました。その試行は計測に含めません。数値を手動補完せず、別の変換版を検証しました。

[Gemma利用規約](https://ai.google.dev/gemma/terms)に同意済みの準備機で、次の操作で試験用重みを取得できます。製品への同梱や再配布は行いません。

```powershell
python -c "from tools.mt_trial import GEMMA_REPO,GEMMA_REV,ARTIFACTS,verify; from huggingface_hub import hf_hub_download; p,h=ARTIFACTS['translategemma']; hf_hub_download(GEMMA_REPO,p.name,revision=GEMMA_REV,local_dir=p.parent); verify(p,h)"
```

モデルと依存物の準備後、オフラインで実行します。出力名は毎回新しくします。

```powershell
python -m tools.quality run outputs/tg1.json --model translategemma
python -m tools.quality run outputs/tg2.json --model translategemma
python -m tools.mt_report outputs/tg1.json outputs/tg2.json --output outputs/tg.md
python -m tools.translate --model translategemma --runs 0 --output outputs/tg-nano.jsonl
python -m tools.translation_report outputs/tg-nano.jsonl
```

最後の2行は合成音声の参照区間をNanoで認識し、正解英文と認識英文を個別に翻訳する試験です。逐次字幕や画面描画を含みません。匿名の独立評価には[評価手順](quality.md)を使います。

## 単文の測定結果

Apple M1 Pro、macOS 27.3、CPU 4スレッド、llama-cpp-python 0.3.19、GPUオフロードなし、貪欲復号。各回を別プロセスで実行し、sandbox-exec で外部通信を禁止しました。開発用58件の順序・原文・確認点を照合し、2回で全件の日本語が一致しました。両回とも単文入力で、質問や参考訳は渡していません。モデルファイルのSHA-256は 81200d03e843d2ec1ece6eeafe7d13cb6e5211e1fcd336ade55790b683a08330 です。

|回|検証・読込秒|業務30問中央値 / P95 秒|全58件最大秒|最大RSS MiB|負荷平均 開始→終了（1/5/15分）|
|---|---:|---:|---:|---:|---|
|1|4.887|0.745 / 1.013|3.545|4991|3.49/3.36/3.75 → 4.77/3.71/3.85|
|2|4.919|0.797 / 1.174|3.718|5001|4.77/3.71/3.85 → 6.85/4.46/4.12|

読込を除き初回推論を含めています。2秒を超えたのは初回のB01と、両回の長文B42・B44です。これは翻訳単体の時間で、Windows 11での字幕の目標達成は未判定です。既存モデルとは試験時刻・負荷が異なります。

## 判断を変える翻訳と検査の限界

|ID|意図|観測と判定|
|---|---|---|
|B07・B14|火曜発送・木曜配達、送料別|両方を保持。送料別の「送料は含まれていません」には既存の自動検査が誤警告しました。|
|B09|6月18日から6月11日に発売を前倒し|イベントの開始日と訳し、6月も抜けました。|
|B28・C02A/B|200超と200以上の区別|対照例がどちらも「200個以上」に一致しました。200個ちょうどの注文を誤って割引対象に含めます。|
|B33|15を50に訂正|五十個ではなく十五個と逆転。Hy-MT2の両設定とFuguMTはこの例の方向を保持しました。|
|B35|月曜より前には到着しない|月曜には届かないと訳し、該当日を否定しました。曜日が一致するため自動検査は無警告です。|
|B36|正午までの承認が条件|正午の期限が消えました。|
|B44|全50個、追加費用なし|数量が抜け、無償の範囲も一括発送だけに読めます。|
|C06A/B|まだです|「まだではありません」と不自然な二重否定になりました。|

すべての出力を採点した正答率ではありません。重大な反例の再現により、この量子化版と入力設定での製品採用を見送ります。判断の向きや比較範囲を変える表現は、曜日・数字の一致と分けて確認する必要があります。

## Nanoを通した音声試験

合成音声16区間（開始・終了合図4件を含む）を1周し、同じ区間について正解英文とNanoの認識英文を別々に翻訳しました。負荷平均は6.85/4.46/4.12 → 5.83/4.55/4.17です。

B33とB35はいずれもNanoが正解英文と完全に同じ文を返し、どちらの入力でも訂正方向と到着日の誤りが再現しました。B36では正解英文末のコンマがNanoではピリオドになり、認識英文側では「正午までに」が末尾に現れました。文の区切りで訳が変化する例として区別します。Windows実機、自然発話、独立した評価者2人による自然さの採点は未実施です。
