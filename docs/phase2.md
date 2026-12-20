# 英日翻訳候補の比較（Phase 2）

製品の採否を決める前の開発用比較です。英語認識の誤りを除くため正解英文から開始します。入力は[評価手順](quality.md)の58件です。最終評価用2組は使いません。

## 再現手順

[Hy-MT2公式GGUF](https://huggingface.co/tencent/Hy-MT2-1.8B-GGUF/tree/6c541cd9ceb0f6ae60efb2c29fb597a498203db1)のQ4_K_MとQ8_0を比較します。[ライセンス](https://huggingface.co/tencent/Hy-MT2-1.8B-GGUF/blob/6c541cd9ceb0f6ae60efb2c29fb597a498203db1/LICENSE.txt)はApache 2.0です。[オフライン環境](offline.md)のPython 3.11、requirements-qwen.txt、既存2モデルを準備します。Hy-MT2は準備機で以下を実行し、models/hymt2を評価機に移します。実行時の自動取得はありません。

```powershell
python -c "from huggingface_hub import hf_hub_download as get; from tools.mt_trial import HY_REV, ARTIFACTS; [get('tencent/Hy-MT2-1.8B-GGUF', f, revision=HY_REV, local_dir='models/hymt2') for f in ['LICENSE.txt', ARTIFACTS['hymt2'][0].name, ARTIFACTS['hymt2-q8'][0].name]]"
```

各モデルを別プロセスで実行し、起動時に重みを検証します。既存ファイルは上書きしないため再試験ごとに新しい出力先を使います。単文試験では前文、要点、参考訳をモデルに渡しません。Hy-MT2はGGUF内のチャット形式と配布元の標準翻訳指示を使用します。追加試験はC05A/B・C06A/Bだけ前の質問と省略補完の指示を加えます。他の54件は入力不変の対照です。モデル設定は[試験用コード](../tools/mt_trial.py)に固定しています。

```powershell
$dir = 'outputs/trial-new'
New-Item -ItemType Directory -Path $dir -ErrorAction Stop
foreach ($i in 1,2) {
  python -m tools.quality run "$dir/hymt2_$i.json" --model hymt2
  python -m tools.quality run "$dir/fugu-prices_$i.json" --model fugu-prices --beam 4
  python -m tools.quality run "$dir/qwen35_$i.json" --model qwen35
}
foreach ($i in 1,2) {
  python -m tools.quality run "$dir/hymt2_ctx$i.json" --model hymt2 --context
}
foreach ($i in 1,2) {
  python -m tools.quality run "$dir/hymt2-q8_$i.json" --model hymt2-q8
}
$files = (Get-ChildItem "$dir/*.json" | Sort-Object LastWriteTime).FullName
python -m tools.mt_report --output "$dir/report.md" $files
```

試験中はネットワークを遮断します。Windowsでは別途CPU使用率を記録してください。レポートは負荷平均が取得できないOSでは未測定と表示します。P95は昇順で上位95%点を切り上げ、業務30問では29番目を使用します。全件の最大値は長い複合文の待ち時間も含みます。人の採点にはモデル名を含む比較レポートを見せず、[匿名票](quality.md)を使います。

## TranslateGemmaの追加検証

[TranslateGemmaの試験記録と手順](translategemma.md)に、使用した配布物、既存モデルとの比較、音声認識を経由した検証を記載します。以下は追加検証前の5構成の記録です。

## 補助環境での判断

Apple M1 Pro、macOS 27.3、CPU 4スレッド、llama-cpp-python 0.3.19、GPUオフロードなし。推論プロセスは sandbox-exec でネットワークを禁止しました。FuguMTは金額変換ありのINT8・探索幅4、生成モデルは貪欲復号です。試験の一部と準備用ダウンロードが重なるため負荷は一定ではありません。Windows 11の性能や速度改善は判定しません。

- B10で「早くても土曜朝」をHy-MT2 Q4、FuguMT、Qwen3.5は「土曜朝までに」とし、Hy-MT2 Q8は「土曜日の朝以降」としました。量子化の違いでこの事例の期限の方向が変わりました。
- B28とC02Aで全候補が「200超」を「200以上」としました。200ちょうどの注文を対象にしてよいかが変わるため、いずれも現設定で業務採用できません。
- C01Aの必要条件は運送会社による正午までの確認です。Hy-MT2 Q4の「金曜日だけ」、Q8の「金曜日のみ」は原文にない曜日制限です。Q4のこの例では既存の検査も警告しません。条件表現の有無だけで正しさは保証できません。
- B14でQwen3.5は送料別を送料込み、B35で月曜を木曜としました。Hy-MT2の2設定はここでは送料別と月曜を保持しました。
- C05A/BでHy-MT2 Q4は前文なしでは「月曜日にやることができます」、標準の前文追加ではどちらも「月曜日に行えます」としました。C06A/Bは「まだです」。前の字幕が読める場合は自然な省略になり得ます。動作を単独で識別できるかは別の評価項目です。

追加の診断は `python -m tools.mt_context outputs/dialogue.json` で実行します。前文なし、対応する質問、質問の交換、無関係な一文を比較します。質問がある場合は明示的に動作を補うよう指示します。4問のうち回答英文は2種類だけで、入れ替えでは同じ組み合わせが再登場します。独立した16問として正答率にしません。

追加診断も2回で全出力が一致しました。質問を交換すると「月曜日に交換部品を発送できます」と「月曜日に交換部品の検査を行います」に分かれました。ただし後者では可能性が実施表明になりました。さらに「Not yet.」は承認・受領とも回答が消えて質問文に戻りました。無関係な前文では「まだです」となりました。省略を常に補う指示は採用しません。前の質問と短い返答を一緒に読める設計を優先します。負荷平均の開始→終了（1/5/15分）は8.52/6.01/5.39 → 8.22/6.02/5.40、8.22/6.02/5.40 → 7.95/6.04/5.42でした。

## 各回の記録

以下の5構成で各2回、同一構成内の訳は58件すべて一致しました。個別の出力はローカルの outputs/phase2/report.md にあります。開始・終了負荷とピークメモリを併記します。

秒単位。読込を除き初回推論を含む。30問は業務例、全件には開始・終了合図も含む。

|構成|30問中央値|30問P95|全件中央値|全件最大|最大RSS MiB|負荷平均 1/5/15分|
|---|---:|---:|---:|---:|---:|---|
|hymt2/sentence|0.369|0.505|0.344|2.265|2246|4.26/3.86/4.67 → 5.60/4.21/4.77|
|fugu-prices/sentence|0.075|0.101|0.069|0.417|278|5.60/4.21/4.77 → 5.95/4.31/4.80|
|qwen35/sentence|0.687|0.838|0.664|2.233|2711|5.95/4.31/4.80 → 6.20/4.58/4.88|
|hymt2/sentence|0.382|0.489|0.370|2.288|2211|6.20/4.58/4.88 → 6.48/4.77/4.94|
|fugu-prices/sentence|0.071|0.112|0.070|0.406|277|6.48/4.77/4.94 → 6.76/4.86/4.97|
|qwen35/sentence|0.673|0.837|0.666|2.270|2712|6.76/4.86/4.97 → 6.49/5.04/5.02|
|hymt2/context|0.394|0.530|0.371|2.413|2163|6.49/5.04/5.02 → 6.52/5.15/5.06|
|hymt2/context|0.369|0.532|0.361|2.269|2252|6.52/5.15/5.06 → 6.31/5.20/5.08|
|hymt2-q8/sentence|0.698|1.085|0.568|3.442|2820|6.05/5.16/5.07 → 6.63/5.44/5.17|
|hymt2-q8/sentence|0.566|0.881|0.541|3.132|3670|6.63/5.44/5.17 → 8.52/6.01/5.39|
