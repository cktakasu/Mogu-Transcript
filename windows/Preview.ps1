#requires -Version 5.1
param([string]$DataFile = "$PSScriptRoot\demo.json", [switch]$SmokeTest,
    [ValidateSet('demo','correction','caption','long','teams','mic')][string]$Source = 'demo',
    [ValidateSet('qwen','qwen35','opus','m2m','fugu','fugu-prices','cat08','cat14','cat33','plamo2')][string]$Model = 'qwen',
    [ValidateSet('400','600','800')][int]$IntervalMs = 800,
    [ValidateSet('400','600')][int]$SilenceMs = 600,
    [ValidateSet('800','1000')][int]$ExtendedMs = 1000,
    [switch]$Early, [switch]$Rolling, [switch]$Retranslate,
    [ValidateSet(1,4)][int]$FuguBeam = 4,
    [ValidateRange(1,8)][int]$MtThreads = 4,
    [ValidateSet('hymt2','translategemma')][string]$FinalModel,
    [int]$Device = -1, [string]$RenderLog = '',
    [ValidateRange(1,8)][int]$AsrThreads)
if ($Retranslate) {
    if (!$PSBoundParameters.ContainsKey('Model')) { $Model = 'fugu-prices' }
    if ($Model -notin 'fugu-prices','fugu' -or $FinalModel) { throw 'Retranslate requires FuguMT only.' }
    if (!$PSBoundParameters.ContainsKey('IntervalMs')) { $IntervalMs = 400 }
    if (!$PSBoundParameters.ContainsKey('MtThreads')) { $MtThreads = 1 }
    if (!$PSBoundParameters.ContainsKey('FuguBeam')) { $FuguBeam = 1 }
    $Rolling = $true
}
if ($RenderLog -and $Source -notin 'correction','caption','long') {
    throw 'Render timing is only available for synthetic fixtures.'
}
if ($Source -in 'teams','mic' -and $Device -lt 0) { throw 'Select a device using python -m tools.live list' }
if ($SmokeTest -and $Source -ne 'demo') { throw 'Smoke test uses demo only' }
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\Meeting.ps1"
Add-Type -AssemblyName PresentationFramework
# Windows PowerShell 5.1 emits the JSON array as a single pipeline item.
$scenes = @((Get-Content -LiteralPath $DataFile -Raw -Encoding UTF8 | ConvertFrom-Json))
$window = [Windows.Markup.XamlReader]::Parse((Get-Content -LiteralPath "$PSScriptRoot\Preview.xaml" -Raw -Encoding UTF8))
$ui = @{}
foreach ($name in 'Preferences','AutoSave','OpenFolder','RecordPath','InputStatus','Glass','Fade','Percent','Handle','Exit','Timeline','Details','Pin','Scene','Play','Reset','Larger','Smaller','Latest','Seek','Rows','ClockText','Empty','History') {
    $ui[$name] = $window.FindName($name)
}
$base = [Uri]::new($PSScriptRoot + '\')
$families = [Windows.Media.Fonts]::GetFontFamilies($base, './fonts/')
$english = $families | Where-Object { $_.Source -match '#Google Sans' } | Select-Object -First 1
$japanese = $families | Where-Object { $_.Source -match '#Noto Sans JP' } | Select-Object -First 1
if (!$english -or !$japanese) { throw 'Missing Google Sans or Noto Sans JP. Extract the fonts folder with the application.' }
$window.FontFamily = [Windows.Media.FontFamily]::new($base, "$($english.Source), $($japanese.Source), Yu Gothic UI")
$ui.Glass.Background = [Windows.Media.SolidColorBrush]::new([Windows.Media.Color]::FromRgb(4,15,26))
$ui.Glass.Background.Opacity = 0.5
$ui.Fade.Add_ValueChanged({
    $ui.Glass.Background.Opacity = 1 - $ui.Fade.Value / 100
    $ui.Percent.Text = '{0:0}%' -f $ui.Fade.Value
})
$ui.Handle.Add_MouseLeftButtonDown({ $window.DragMove() })
$ui.Exit.Add_Click({ $window.Close() })
$ui.Details.Add_Click({
    if ($Source -ne 'demo') {
        $ui.Preferences.Visibility = if ($ui.Preferences.IsVisible) {'Collapsed'} else {'Visible'}
        return
    }
    $ui.Timeline.Visibility = if ($ui.Timeline.IsVisible) {'Collapsed'} else {'Visible'}
})
$state = @{
    frames = @(); index = 0; rows = @{}; removedThrough = -1; anchor = $null; inset = 0.0; font = 26; offset = 0.0
    clock = [Diagnostics.Stopwatch]::new(); following = $true; setting = $false
}
$timer = [Windows.Threading.DispatcherTimer]::new()
$timer.Interval = [TimeSpan]::FromMilliseconds(40)

function Set-Following([bool]$enabled) {
    $state.following = $enabled
    if ($enabled) {
        $state.anchor = $null
        $ui.Latest.Foreground = 'White'
        $ui.Latest.ToolTip = 'Following live captions'
    } else {
        $ui.Latest.Foreground = '#65FFE3'
        $ui.Latest.ToolTip = 'Jump to the latest caption and resume following'
    }
}

function Save-ReadingPosition {
    $offset = $ui.History.VerticalOffset
    foreach ($panel in $ui.Rows.Children) {
        $top = [Windows.Media.VisualTreeHelper]::GetOffset($panel).Y
        if ($top + $panel.ActualHeight + $panel.Margin.Bottom -gt $offset) {
            $state.anchor = $panel
            $state.inset = $offset - $top
            break
        }
    }
}

function Get-HistoryTarget([bool]$following, [double]$limit, [double]$top, [double]$height, [double]$inset) {
    if ($following) { return $limit }
    $inside = [Math]::Min($inset, [Math]::Max(0.0, $height - 1.0))
    return [Math]::Min($limit, [Math]::Max(0.0, $top + $inside))
}

function Restore-ReadingPosition {
    $top = $height = 0.0
    if (!$state.following) {
        if (!$state.anchor) { return }
        $top = [Windows.Media.VisualTreeHelper]::GetOffset($state.anchor).Y
        $height = $state.anchor.ActualHeight + $state.anchor.Margin.Bottom
    }
    $target = Get-HistoryTarget $state.following $ui.History.ScrollableHeight $top $height $state.inset
    if ([Math]::Abs($target - $ui.History.VerticalOffset) -gt 0.5) {
        $ui.History.ScrollToVerticalOffset($target)
    }
}

function Show-Latest {
    Set-Following $true
    $ui.History.ScrollToEnd()
}

function Set-ColumnWidths {
    $width = $ui.History.ViewportWidth
    if ($width -lt 1) { return }
    $head = $ui.History.Parent.ColumnDefinitions
    $ratio = $head[0].ActualWidth / [Math]::Max(1.0, ($head[0].ActualWidth + $head[2].ActualWidth))
    foreach ($row in $state.rows.Values) {
        $row.left.Width = [Math]::Max(1.0, $width * $ratio - 1)
        $row.right.Width = [Math]::Max(1.0, $width - $row.left.Width - 2)
    }
}

function Set-CaptionFont($body) {
    $body.FontSize = $state.font
    $body.LineStackingStrategy = 'BlockLineHeight'
    $body.LineHeight = $state.font * 1.3
}

function Add-CaptionCell($panel, $language) {
    $box = [Windows.Controls.StackPanel]::new()
    $label = [Windows.Controls.TextBlock]::new()
    $label.Margin = '16,3,16,3'
    $label.FontSize = 15
    $label.FontWeight = 'SemiBold'
    $label.TextWrapping = 'Wrap'
    $body = [Windows.Controls.TextBlock]::new()
    $body.Margin = '16,6,16,0'
    $body.Language = [Windows.Markup.XmlLanguage]::GetLanguage($language)
    $body.TextWrapping = 'Wrap'
    Set-CaptionFont $body
    [void]$box.Children.Add($body)
    [void]$box.Children.Add($label)
    $box.Effect = [Windows.Media.Effects.DropShadowEffect]::new()
    $box.Effect.BlurRadius = 3
    $box.Effect.ShadowDepth = 1
    $box.Effect.Opacity = 1
    [void]$panel.Children.Add($box)
    return $box
}

function Show-Frame($frame) {
    if ([long]$frame.group -le $state.removedThrough) { return }
    $key = [string]$frame.group
    if (!$state.rows.ContainsKey($key)) {
        $panel = [Windows.Controls.StackPanel]::new()
        $panel.Tag = $key
        $panel.Orientation = 'Horizontal'
        $panel.Margin = '0,0,0,4'
        $left = Add-CaptionCell $panel 'en-US'
        $right = Add-CaptionCell $panel 'ja-JP'
        $state.rows[$key] = @{left=$left; right=$right; version=-1; waiting=$false; closed=$false}
        [void]$ui.Rows.Children.Add($panel)
        Set-ColumnWidths
        $ui.Empty.Visibility = 'Collapsed'
    }
    $row = $state.rows[$key]
    # Legacy demo frames predate the explicit translation state.
    $waiting = if ($null -ne $frame.pending) { [bool]$frame.pending } else {
        $frame.status -in @('翻訳中','前の暫定訳・更新中')
    }
    $version = [long]$frame.update
    if ($row.closed -or $version -lt $row.version) { return }
    if ($version -eq $row.version -and (!$row.waiting -or $waiting)) { return }
    $row.version = $version
    $row.waiting = $waiting
    $row.closed = [bool]$frame.final -and !$waiting
    if ($row.left.Children[0].Text -cne $frame.english) {
        $row.left.Children[0].Text = $frame.english
    }
    $row.left.Children[1].Foreground = '#96EDFF'
    $row.left.Children[1].Text = if ($frame.final) {''} else {'Draft'}
    $warn = ($frame.flags.Count -gt 0 -or $frame.status -eq '翻訳失敗')
    $visibleJapanese = $frame.japanese
    if (!$visibleJapanese -and !$row.closed -and !$warn -and $frame.reading_preview) {
        $visibleJapanese = $frame.reading_preview
    }
    if ($row.right.Children[0].Text -cne $visibleJapanese) {
        $row.right.Children[0].Text = $visibleJapanese
    }
    $row.right.Children[1].Foreground = if ($warn) {'#FFDC58'} else {'#96EDFF'}
    $statusText = if (($frame.translation_final -or $frame.status -eq '原文確定') -and !$warn) {
        ''
    } elseif ($null -ne $frame.display_status) {
        $frame.display_status
    } elseif ($warn) { 'Review translation' } elseif ($waiting) { 'Translating…' } else { 'Draft' }
    if ($warn) { $statusText = '⚠ ' + $statusText }
    $row.right.Children[1].Text = $statusText
    foreach ($cell in $row.left,$row.right) {
        $cell.Children[1].Visibility = if ($cell.Children[1].Text) {'Visible'} else {'Collapsed'}
    }
}

function Show-LiveCaption($message) {
    Show-Frame $message
    if ($ui.Rows.Children.Count -gt 150) {
        $oldest = $ui.Rows.Children[0]
        $state.removedThrough = [long]$oldest.Tag
        $state.rows.Remove($oldest.Tag)
        $ui.Rows.Children.RemoveAt(0)
        if ($oldest -eq $state.anchor) {
            $state.anchor = $ui.Rows.Children[0]
            $state.inset = 0.0
        }
    }
    $state.restore = $true
}

function Clear-Captions {
    $state.index = 0
    $state.rows.Clear()
    $state.removedThrough = -1
    $ui.Rows.Children.Clear()
    $ui.Empty.Visibility = 'Visible'
    Set-Following $true
}

function Show-Position([double]$seconds) {
    $seconds = [Math]::Min($seconds, $ui.Seek.Maximum)
    if ($state.index -gt 0 -and $state.frames[$state.index - 1].at -gt $seconds) { Clear-Captions }
    $changed = $false
    while ($state.index -lt $state.frames.Count -and $state.frames[$state.index].at -le $seconds) {
        Show-Frame $state.frames[$state.index]
        $state.index++
        $changed = $true
    }
    if ($changed) { $state.restore = $true }
    $ui.ClockText.Text = '{0:0.0} / {1:0.0} s' -f $seconds, $ui.Seek.Maximum
    $state.setting = $true
    $ui.Seek.Value = $seconds
    $state.setting = $false
    if ($seconds -ge $ui.Seek.Maximum) { Stop-Replay }
}

function Stop-Replay {
    $timer.Stop()
    $state.clock.Reset()
    $ui.Play.Content = 'Play'
}

function Set-TextSize([int]$delta) {
    $state.font = [Math]::Min(36, [Math]::Max(14, ($state.font + $delta)))
    foreach ($row in $state.rows.Values) {
        Set-CaptionFont $row.left.Children[0]
        Set-CaptionFont $row.right.Children[0]
    }
    $state.restore = $true
}

foreach ($scene in $scenes) { [void]$ui.Scene.Items.Add($scene.label) }
$ui.Scene.Add_SelectionChanged({
    Stop-Replay
    Clear-Captions
    $state.frames = $scenes[$ui.Scene.SelectedIndex].frames
    $ui.Seek.Maximum = [double]$state.frames[-1].at
    Show-Position 0
})
$ui.Scene.SelectedIndex = 0
$ui.Play.Add_Click({
    if ($timer.IsEnabled) { Stop-Replay; return }
    if ($ui.Seek.Value -ge $ui.Seek.Maximum) { Show-Position 0 }
    $state.offset = $ui.Seek.Value
    $state.clock.Restart()
    $timer.Start()
    $ui.Play.Content = 'Pause'
})
$timer.Add_Tick({ Show-Position ($state.offset + $state.clock.Elapsed.TotalSeconds) })
$ui.Seek.Add_ValueChanged({
    if (!$state.setting) {
        $state.offset = $ui.Seek.Value
        if ($timer.IsEnabled) { $state.clock.Restart() }
        Show-Position $state.offset
    }
})
if ($Source -eq 'demo') { $ui.Reset.Add_Click({ Stop-Replay; Clear-Captions; Show-Position 0 }) }
$ui.History.Parent.Add_LayoutUpdated({
    $width = $ui.History.ViewportWidth
    $left = $ui.History.Parent.ColumnDefinitions[0].ActualWidth
    if ($state.width -ne $width -or $state.left -ne $left) {
        $state.width = $width
        $state.left = $left
        Set-ColumnWidths
        $state.restore = $true
    }
    if ($state.restore -and $ui.Rows.IsArrangeValid) {
        $state.restore = $false
        Restore-ReadingPosition
    }
})
$ui.History.Add_ScrollChanged({
    param($sender,$event)
    if ($event.ExtentHeightChange -ne 0 -or $event.ViewportHeightChange -ne 0) {
        Restore-ReadingPosition
    } elseif ($event.VerticalChange -ne 0) {
        Set-Following ($sender.ScrollableHeight - $sender.VerticalOffset -lt 2)
        if (!$state.following) { Save-ReadingPosition }
    }
})
Set-Following $true
$ui.Latest.Add_Click({ Show-Latest })
$ui.History.Add_PreviewKeyDown({
    param($sender,$event)
    if ($event.Key -eq 'End') { Show-Latest; $event.Handled = $true }
})
$ui.Smaller.Add_Click({ Set-TextSize -2 })
$ui.Larger.Add_Click({ Set-TextSize 2 })
$ui.Pin.Add_Click({ $window.Topmost = [bool]$ui.Pin.IsChecked })
$window.Add_Closed({ Stop-Replay })

if ($Source -ne 'demo') {
    $ui.Scene.Visibility = 'Collapsed'
    $ui.Details.Content = 'Settings'
    $settingsDir = Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'Mogu Transcript'
    $recordsDir = Join-Path $settingsDir 'Meetings'
    $ui.RecordPath.Text = $recordsDir
    $meeting = [ordered]@{}
    $state.started = Get-Date
    try { $ui.AutoSave.IsChecked = Get-AutoSave $settingsDir } catch {
        $ui.AutoSave.IsChecked = $false
        [void][Windows.MessageBox]::Show('設定を読み込めません。今回は終了時に保存を確認します。')
    }
    $ui.AutoSave.Add_Click({
        try { Set-AutoSave $settingsDir ([bool]$ui.AutoSave.IsChecked) } catch {
            $ui.AutoSave.IsChecked = !$ui.AutoSave.IsChecked
            [void][Windows.MessageBox]::Show($window, '設定を保存できません。変更を取り消しました。')
        }
    })
    $ui.OpenFolder.Add_Click({
        try {
            [void][IO.Directory]::CreateDirectory($recordsDir)
            Invoke-Item -LiteralPath $recordsDir
        } catch { [void][Windows.MessageBox]::Show($window, '保存先を開けません。') }
    })
    $ui.Play.Visibility = 'Collapsed'
    $ui.Reset.ToolTip = 'Stop input and close'
    $ui.Reset.Add_Click({ $window.Close() })
    $ui.Empty.Text = 'Loading models…'
    $ui.InputStatus.Visibility = 'Visible'
    $ui.InputStatus.Text = "Test · $Source"
    $root = Split-Path -Parent $PSScriptRoot
    $info = [Diagnostics.ProcessStartInfo]::new()
    $info.FileName = Join-Path $root '.venv\Scripts\python.exe'
    $info.WorkingDirectory = $root
    $info.Arguments = "-X utf8 -u -m tools.live $Source --model $Model --device $Device --parent $PID"
    if ($PSBoundParameters.ContainsKey('AsrThreads')) { $info.Arguments += " --threads $AsrThreads" }
    $info.Arguments += " --interval-ms $IntervalMs --silence-ms $SilenceMs --extended-ms $ExtendedMs"
    if ($Early) { $info.Arguments += ' --early' }
    $info.Arguments += " --mt-threads $MtThreads --fugu-beam $FuguBeam"
    if ($Retranslate) { $info.Arguments += ' --retranslate' }
    if ($Rolling) { $info.Arguments += ' --rolling' }
    if ($FinalModel) { $info.Arguments += " --final-model $FinalModel" }
    $info.UseShellExecute = $false
    $info.RedirectStandardOutput = $true
    $info.CreateNoWindow = $true
    if ($RenderLog) {
        $logPath = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($RenderLog)
        $renderFile = [IO.File]::Open($logPath, 'CreateNew', 'Write', 'None')
        $renderClock = [Diagnostics.Stopwatch]::new()
        $renderPending = @{}
        $renderRows = [Collections.Generic.List[object]]::new()
        $onRender = [EventHandler]{
            if (!$renderPending.Count) { return }
            $at = $renderClock.Elapsed.TotalMilliseconds
            foreach ($sample in $renderPending.Values) {
                $sample.render_ms = $at
                $renderRows.Add($sample)
            }
            $renderPending.Clear()
        }
    }
    try { $child = [Diagnostics.Process]::Start($info) } catch {
        if ($RenderLog) { $renderFile.Dispose() }
        throw
    }
    $state.line = $child.StandardOutput.ReadLineAsync()
    $poll = [Windows.Threading.DispatcherTimer]::new()
    $poll.Interval = [TimeSpan]::FromMilliseconds(40)
    $poll.Add_Tick({
        try {
            for ($i=0; $i -lt 32 -and $state.line.IsCompleted; $i++) {
                $line = $state.line.GetAwaiter().GetResult()
                if ($null -eq $line) { throw 'Input stopped or model failed to load' }
                $message = ConvertFrom-Json -InputObject $line
                switch ($message.kind) {
                    'ready' {
                        if ($RenderLog) { $renderClock.Restart() }
                        $state.started = Get-Date
                        $state.device = "$Source  $($message.name)"
                        $ui.InputStatus.ToolTip = $state.device
                        $ui.InputStatus.Text = "Test · $($state.device)"
                        $ui.Empty.Text = 'Waiting for audio…'
                    }
                    'level' { $ui.InputStatus.Text = "Test · $($message.percent)%  $($state.device)" }
                    'caption' {
                        if ($RenderLog) {
                            # Only the last revision of a group in a render pass can be visible.
                            $renderPending[[string]$message.group] = @{
                                receive_ms = $renderClock.Elapsed.TotalMilliseconds
                                render_ms = $null
                                frame = $message
                            }
                        }
                        Update-MeetingRecord $meeting $message
                        Show-LiveCaption $message
                    }
                    'complete' {
                        $poll.Stop()
                        $state.testComplete = $true
                        $ui.InputStatus.Text = 'Test complete'
                        return
                    }
                    default { throw 'Invalid caption data' }
                }
                $state.line = $child.StandardOutput.ReadLineAsync()
            }
        } catch {
            $poll.Stop()
            if (!$child.HasExited) { $child.Kill() }
            $ui.InputStatus.Text = 'Check device or model'
            $ui.Empty.Text = $ui.InputStatus.Text
            $ui.InputStatus.ToolTip = $_.Exception.Message
        }
    })
    $window.Add_Closing({
        param($sender,$event)
        $poll.Stop()
        if (!$child.HasExited) { $child.Kill() }
        if (!$meeting.Count) { return }
        $ui.InputStatus.Text = 'Input stopped'
        if (!$ui.AutoSave.IsChecked) {
            $answer = [Windows.MessageBox]::Show($window, "Save captions as a text file?`n$recordsDir`nCancel keeps the captions open with audio stopped.", 'End meeting', 'YesNoCancel', 'Question', 'Cancel')
            if ($answer -eq 'Cancel') { $event.Cancel = $true; return }
            if ($answer -eq 'No') { return }
        }
        try {
            [void](Save-MeetingRecord $meeting $recordsDir $state.started)
        } catch {
            $event.Cancel = $true
            [void][Windows.MessageBox]::Show($window, "Could not save captions.`n$recordsDir`nCheck disk space and write permissions, then close again. To discard, turn off auto-save in Settings.")
        }
    })
    try {
        if ($RenderLog) { [Windows.Media.CompositionTarget]::add_Rendering($onRender) }
        $poll.Start()
        [void]$window.ShowDialog()
    } finally {
        $poll.Stop()
        if (!$child.HasExited) { $child.Kill() }
        $child.Dispose()
        if ($RenderLog) {
            [Windows.Media.CompositionTarget]::remove_Rendering($onRender)
            try {
                $report = @{source=$Source; model=$Model; origin='ready_received'
                    threads=$(if ($AsrThreads) { $AsrThreads } elseif ($Retranslate) { 2 } else { 4 })
                    fugu_beam=$FuguBeam; mt_threads=$MtThreads; interval_ms=$IntervalMs; silence_ms=$SilenceMs; extended_ms=$ExtendedMs
                    early=($Early -or $Rolling); rolling=[bool]$Rolling; retranslate=[bool]$Retranslate; final_model=$FinalModel
                    complete=$state.testComplete -eq $true; frames=$renderRows; unrendered=@($renderPending.Values)}
                $bytes = [Text.Encoding]::UTF8.GetBytes(($report | ConvertTo-Json -Depth 8))
                $renderFile.Write($bytes, 0, $bytes.Length)
            } finally { $renderFile.Dispose() }
        }
    }
    return
}

if ($SmokeTest) {
    $window.Show()
    try {
        foreach ($value in 0,100,50) {
            $ui.Fade.Value = $value
            if ($ui.Glass.Background.Opacity -ne (1 - $value / 100)) { throw 'Transparency' }
        }
        for ($i=0; $i -lt $scenes.Count; $i++) {
            $ui.Scene.SelectedIndex = $i
            if ($ui.Scene.SelectedItem -isnot [string] -or !$ui.Scene.SelectedItem -or
                $ui.Scene.SelectedItem -ne $scenes[$i].label) { throw 'Invalid scene label' }
            Show-Position $ui.Seek.Maximum
            $window.UpdateLayout()
            if (!$state.rows.Count -or $state.index -ne $state.frames.Count) { throw 'Missing rows' }
            foreach ($row in $state.rows.Values) {
                if ($row.left.ActualWidth -lt 100 -or $row.right.ActualWidth -lt 100) { throw 'Column size' }
            }
            Show-Position 0
            if ($state.rows.Count) { throw 'Rewind failed' }
        }
        Clear-Captions
        $testFrame = @{group=1; update=2; final=$true; pending=$true; english='Yes'
            japanese=''; flags=@(); status='翻訳中'; translation_final=$false}
        Show-Frame $testFrame
        $testFrame.pending = $false
        $testFrame.translation_final = $true
        $testFrame.status = '原文確定'
        $testFrame.japanese = 'はい'
        Show-Frame $testFrame
        $testFrame.japanese = '誤更新'
        foreach ($version in 1,2,3) {
            $testFrame.update = $version
            Show-Frame $testFrame
        }
        if ($state.rows['1'].right.Children[0].Text -ne 'はい') { throw 'Final overwritten' }
        Clear-Captions
        # Exercise the real scroll viewer across reflow and a new arrival.
        $testFrame.japanese = '日本語の字幕を読み返しています。'
        $testFrame.english = 'Reading the previous captions.'
        foreach ($number in 1..20) {
            $testFrame.group = $number
            Show-Frame $testFrame
        }
        $window.UpdateLayout()
        Show-Latest
        $window.UpdateLayout()
        if ($ui.History.ScrollableHeight -le 100) { throw 'No scroll range' }
        $ui.History.ScrollToVerticalOffset(180)
        $window.UpdateLayout()
        if ($state.following -or !$state.anchor) { throw 'Reading position not captured' }
        $anchor = $state.anchor
        $before = [Windows.Media.VisualTreeHelper]::GetOffset($anchor).Y - $ui.History.VerticalOffset
        Set-TextSize 4
        $testFrame.group = 21
        Show-Frame $testFrame
        $window.UpdateLayout()
        $window.UpdateLayout()
        $after = [Windows.Media.VisualTreeHelper]::GetOffset($anchor).Y - $ui.History.VerticalOffset
        if ($state.following -or [Math]::Abs($before - $after) -gt 2) { throw 'Reading position moved' }
        $ui.Latest.RaiseEvent([Windows.RoutedEventArgs]::new([Windows.Controls.Button]::ClickEvent))
        $window.UpdateLayout()
        if (!$state.following -or $ui.History.ScrollableHeight - $ui.History.VerticalOffset -gt 2) {
            throw 'Latest caption not visible'
        }
        # Use the live path, including removal of rows and late translations.
        foreach ($number in 22..150) {
            $testFrame.group = $number
            Show-LiveCaption $testFrame
        }
        $window.UpdateLayout()
        $window.UpdateLayout()
        if ($ui.History.ScrollableHeight - $ui.History.VerticalOffset -gt 2) { throw 'Follow lost at limit' }
        $second = $ui.Rows.Children[1]
        $ui.History.ScrollToVerticalOffset([Windows.Media.VisualTreeHelper]::GetOffset($second).Y + 10)
        $window.UpdateLayout()
        if ($state.anchor -ne $second) { throw 'Second row not captured' }
        $testFrame.group = 151
        Show-LiveCaption $testFrame
        $window.UpdateLayout()
        $window.UpdateLayout()
        if ($state.anchor -ne $second -or [Math]::Abs($ui.History.VerticalOffset - 10) -gt 2) {
            throw 'Reading position moved after eviction'
        }
        $testFrame.group = 152
        Show-LiveCaption $testFrame
        $window.UpdateLayout()
        $window.UpdateLayout()
        if ($state.following -or $state.anchor.Tag -ne '3' -or $ui.History.VerticalOffset -gt 2) {
            throw 'Missing fallback after anchor eviction'
        }
        $testFrame.group = 1
        Show-LiveCaption $testFrame
        if ($state.rows.Count -ne 150 -or $ui.Rows.Children.Count -ne 150 -or
            $state.removedThrough -ne 2 -or $state.rows.ContainsKey('1')) {
            throw 'Late caption restored an evicted row'
        }
        Show-Latest
        $window.UpdateLayout()
        if ($ui.History.ScrollableHeight - $ui.History.VerticalOffset -gt 2) { throw 'Return after eviction' }
        Write-Output 'OK'
    } finally { $window.Close() }
} else {
    Show-Position $ui.Seek.Maximum
    [void]$window.ShowDialog()
}
