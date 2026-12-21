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
    $review = [ordered]@{}
    $draft = @{group=1; update=1; start_ms=0; english='Send more than 200 units.'
        japanese='200台以上送ってください。'; pending=$false; final=$false; closed=$false
        translation_final=$false; flags=@(); status='暫定'}
    Update-MeetingRecord $review $draft
    $held = $draft.Clone()
    $held.update = 2
    $held.final = $true
    $held.closed = $true
    $held.japanese = ''
    $held.status = '訳を保留・原文を確認'
    $held.flags = @('200の境界条件を確認')
    Update-MeetingRecord $review $held
    Update-MeetingRecord $review $draft
    $saved = [IO.File]::ReadAllText((Save-MeetingRecord $review $dir $now))
    if ($saved.Contains($draft.japanese) -or !$saved.Contains($held.english) -or
        !$saved.Contains($held.status) -or !$saved.Contains($held.flags[0])) { throw 'Withheld translation leaked' }
    $interim = [ordered]@{}
    $partial = @{group=1; update=1; start_ms=0; english='The price is 120 dollars.'
        japanese=''; pending=$false; final=$false; closed=$false; translation_final=$false
        preview_kind='partial_mt'; reading_preview='価格は…'; flags=@(); status='重要事項を確認中'}
    Update-MeetingRecord $interim $partial
    $saved = [IO.File]::ReadAllText((Save-MeetingRecord $interim $dir $now))
    if ($saved.Contains($partial.reading_preview) -or !$saved.Contains($partial.english) -or
        !$saved.Contains($partial.status)) { throw 'Partial translation leaked' }
    'OK'
} finally {
    if ([IO.Directory]::Exists($dir)) { [IO.Directory]::Delete($dir, $true) }
}
