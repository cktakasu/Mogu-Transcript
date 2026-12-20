#requires -Version 5.1
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\Meeting.ps1"
$dir = [IO.Path]::Combine([IO.Path]::GetTempPath(), [guid]::NewGuid().ToString('N'))
try {
    if (Get-AutoSave $dir) { throw 'Default should be off' }
    Set-AutoSave $dir $true
    if (!(Get-AutoSave $dir)) { throw 'Not persisted' }
    Set-AutoSave $dir $false
    if (Get-AutoSave $dir) { throw 'Not disabled' }
    $records = [ordered]@{}
    $now = Get-Date
    if (Save-MeetingRecord $records $dir $now) { throw 'Empty output' }
    foreach ($group in 1..152) {
        $row = @{group=$group; update=1; start_ms=($group * 1000); english="Test $group"; japanese='古い訳'
            final=$true; pending=$true; closed=$false; flags=@(); status='翻訳中'; translation_final=$false}
        Update-MeetingRecord $records $row
        if ($group -eq 152) { continue }
        $done = $row.Clone()
        $done.pending = $false
        $done.closed = $true
        $done.translation_final = $true
        $done.japanese = "字幕 $group"
        if ($group -eq 1) { $done.flags = @('数値を確認') }
        Update-MeetingRecord $records $done
        Update-MeetingRecord $records $row
    }
    $path = Save-MeetingRecord $records $dir $now
    $text = [IO.File]::ReadAllText($path)
    if (($text -split 'Test ').Count -ne 153 -or !$text.Contains('[00:02:32.000] Test 152') -or
        !$text.Contains('字幕 151') -or !$text.Contains('数値を確認') -or $text.Contains('古い訳') -or
        !$text.Contains('翻訳処理中') -or $text.IndexOf('Test 100') -lt $text.IndexOf('Test 90')) { throw 'Output mismatch' }
    if ((Save-MeetingRecord $records $dir $now) -eq $path) { throw 'Overwrite' }
    $failed = $false
    try { Save-MeetingRecord $records $path $now } catch { $failed = $true }
    if (!$failed -or $records.Count -ne 152) { throw 'Lost records on failure' }
    'OK'
} finally {
    if ([IO.Directory]::Exists($dir)) { [IO.Directory]::Delete($dir, $true) }
}
