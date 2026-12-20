# 英日字幕の評価手順（Phase 1）

モデル準備済みの環境で、プロジェクト直下から実行します。試験教材専用です。実会議の内容を入力しません。出力は上書きしないため再実行時は別名を指定します。

## 翻訳と独立採点

```powershell
python -m tools.quality run outputs/trial.json --model fugu-prices --beam 4
python -m tools.quality sheet outputs/trial.json outputs/judge1.csv
python -m tools.quality sheet outputs/trial.json outputs/judge2.csv
python -m tools.quality score outputs/trial.json outputs/judge1.csv outputs/judge2.csv
```

開発用30問、既存音声の正解英文16件（合図4件を別集計）、[対照例](../fixtures/translation-context.tsv)12件を処理します。今回は単文の基準測定で、前文は評価者だけに見せます。複数モデルの比較時は試験名を匿名化し、評価者にJSONは渡しません。試験IDは入力・出力・設定を含むJSON内容のハッシュです。再現用にモデルの版、実行環境とコードの差分も別途保管します。

日英を読める2人が各自のCSVの末尾5列だけを独立に記入します。数字や引用符を自動変換しないUTF-8対応エディタで扱います。

|列|判定|
|---|---|
|meaning|意味が正しければ1、誤りや欠落は0|
|context_ok|前文と矛盾せず余計な補完がなければ1、違えば0。前文がない場合も根拠のない補完を確認|
|natural|5 自然、4 軽い違和感、3 読み返せば理解、2 解釈困難、1 理解不能|
|critical|行動や判断を変える誤り・欠落は1、その他0。訳が空なら1|
|reason|意味・文脈の誤りまたは自然さ2以下の場合に理由を記入|

原文・訳文・要点の編集、行の欠落、別試験との混同、未採点はエラーです。2人の不一致は再審査します。critical_either は片方でも重大としたID、critical_without_warning はそのうち自動警告の出なかったIDです。自動採用判定はしません。

## 表示時間

試験画面を人が確認し、1発話ごとに発話開始からの整数ミリ秒で表示変化を記録します。発話ID・更新番号・元の測定時刻は別の原記録で残します。以下は計算確認用の架空例です。

```json
{"ready_ms":500,"stop_ms":1000,"events":[[100,"wrong"],[600,"correct"],[700,"wrong"],[800,"blank"],[900,"correct"]]}
```

`python -m tools.quality timing outputs/example.json` で計算します。ready_ms は判断に必要な語の終了、stop_ms は観測終了です。初期状態は blank（空欄）、partial は未完だが誤断定なし、wrong は明確な誤訳、correct は正しい判断が可能な表示です。後から加わった条件で以前の訳が誤解を招く場合は、画面が変わらなくてもその時刻に状態を更新します。例では誤訳合計600ms、情報がそろった後の誤訳200ms、同区間の空欄100ms、安定まで400msです。最後まで安定しない場合は null で失敗として扱います。未発話の条件を先読みできないこと自体は誤訳にしません。

## 未使用問題の管理

ローカルの outputs/phase1-reserve にA・B各30問の英文と判定要点、SHA256SUMS、空の評価票を保管しました。Git管理外のため別PCにはこのフォルダーを別途移します。2組は同一参加者に同じ問題を出さないための候補です。モデル調整には使いません。

```powershell
python -m tools.acceptance template outputs/teams-new.csv --reserve outputs/phase1-reserve/A.tsv
python -m tools.acceptance score outputs/teams-new.csv --reserve outputs/phase1-reserve/A.tsv
```

従来の[採点方法](offline.md)に加え、教材のファイル全体のハッシュを検査します。従来のSpeak-Test.ps1は既存の開発問題を読むため、この未使用問題の提示には使えません。未使用問題は文章案の段階です。利用許諾済みの人声・合成音声の準備、問題の独立確認、音声ハッシュ・判断時刻・期限の固定、Windows上の実表示と回答の計測は未実施です。評価票の合格だけでは製品採用を判定しません。
