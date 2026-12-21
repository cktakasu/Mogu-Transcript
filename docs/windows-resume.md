# Windows 11で開発を再開する

Windows 11 x64、Python 3.11 x64（pyランチャー、pip、venv付き）が対象です。既存のGit作業フォルダーをCodexで開き、mainで以下を実行します。

```powershell
git status -sb
git pull --ff-only
.\windows\Start-Fugu.cmd
```

1. 作業中の差分がある場合は保持してください。旧ZIPの未コミット変更と競合したら、元のフォルダーを残したまま別の場所に `git clone https://github.com/cktakasu/Mogu-Transcript.git` します。
2. ソース、テスト、手順はpullで揃います。ローカルのモデルと仮想環境はGit管理外です。起動時に確認し、揃っていれば通信せずに開始します。不足時にYを入力すると、PyPIから依存パッケージ、Hugging Faceから不足モデルを準備し、テストします。準備だけ行う場合は `windows\Prepare-Fugu.cmd` を使用します。ハッシュ不一致の場合は破損ファイルを確認してください。自動削除しません。
3. 音声入力なしの合成音声試験で15から50への訂正、金曜日、英語との対応を確認します。Start.cmdは記録済みの画面デモです。
4. [初訳の計測手順](first-translation.md)で長文、実画面の時間と保留率を確認します。会議入力は[実機検証ガイド](windows11-test.md)を参照し、逐次再翻訳には -Retranslate を指定します。業務利用判定は保留です。

完全オフラインの別PCには、接続可能なWindowsの新規クローンで `powershell.exe -NoProfile -File .\Setup.ps1 -Mode Stage -Model fugu-prices` を実行して作ったwheelhouseとmodelsをリポジトリ直下にコピーします。.venvはコピーしません。以下をリポジトリ直下で実行します。

```powershell
powershell.exe -NoProfile -File .\Setup.ps1 -Mode Offline -Model fugu-prices
.\.venv\Scripts\python.exe -B -m unittest discover -s tests
powershell.exe -NoProfile -File .\windows\Test-Meeting.ps1
```

前回はMac上の合成音声18件で、部分訳込み1秒以内が10件、従来の字幕本文は6件です。次はWindowsの描画遅延、条件や否定の脱落、長文で要点を理解できるまでの時間を優先してください。モデルの外部配布には各利用条件の確認が必要です。
