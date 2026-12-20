# Local text records only. Keep history independent of the visible row limit.
function Get-AutoSave([string]$folder) {
    $path = [IO.Path]::Combine($folder, 'autosave.txt')
    return ([IO.File]::Exists($path) -and [IO.File]::ReadAllText($path) -ceq 'on')
}

function Set-AutoSave([string]$folder, [bool]$enabled) {
    $path = [IO.Path]::Combine($folder, 'autosave.txt')
    if (!$enabled) {
        [IO.File]::Delete($path)
        return
    }
    [void][IO.Directory]::CreateDirectory($folder)
    [IO.File]::WriteAllText($path, 'on')
}

function Update-MeetingRecord($records, $frame) {
    $key = [string]$frame.group
    $old = $records[$key]
    if ($old -and ($old.closed -or $old.update -gt $frame.update -or
        ($old.update -eq $frame.update -and (!$old.pending -or $frame.pending)))) { return }
    $records[$key] = $frame
}

function Save-MeetingRecord($records, [string]$folder, [datetime]$started) {
    if (!$records.Count) { return }
    $body = [Text.StringBuilder]::new()
    [void]$body.AppendLine("Mogu Transcript  $($started.ToString('yyyy-MM-dd HH:mm:ss'))")
    [void]$body.AppendLine('時刻は音声入力開始からの経過時間です。機械翻訳には誤りが含まれる場合があります。')
    foreach ($row in $records.Values) {
        $ms = [long]$row.start_ms
        $time = [TimeSpan]::FromMilliseconds($ms)
        $label = '{0:00}:{1:00}:{2:00}.{3:000}' -f [Math]::Floor($time.TotalHours),$time.Minutes,$time.Seconds,$time.Milliseconds
        [void]$body.AppendLine()
        [void]$body.AppendLine("[$label] $($row.english)")
        if (!$row.final) { [void]$body.AppendLine('※ 原文は暫定です') }
        if ($row.pending) {
            [void]$body.AppendLine('※ 翻訳処理中に終了しました')
        } elseif (!$row.japanese) {
            [void]$body.AppendLine("※ $($row.status)")
        } else {
            [void]$body.AppendLine($row.japanese)
            if (!$row.translation_final) { [void]$body.AppendLine("※ $($row.status)") }
        }
        if ($row.flags.Count) { [void]$body.AppendLine('※ ' + ($row.flags -join '、')) }
    }
    [void][IO.Directory]::CreateDirectory($folder)
    $name = 'Meeting-' + $started.ToString('yyyyMMdd-HHmmss') + '-' + [guid]::NewGuid().ToString('N').Substring(0,8)
    $path = [IO.Path]::Combine($folder, "$name.txt")
    $temp = [IO.Path]::Combine($folder, [IO.Path]::GetRandomFileName())
    $file = [IO.File]::Open($temp, 'CreateNew', 'Write', 'None')
    try {
        try {
            $writer = [IO.StreamWriter]::new($file, [Text.UTF8Encoding]::new($true))
            try { $writer.Write($body.ToString()) } finally { $writer.Dispose() }
        } finally { $file.Dispose() }
        [IO.File]::Move($temp, $path)
    } finally {
        if ([IO.File]::Exists($temp)) { [IO.File]::Delete($temp) }
    }
    return $path
}
