#requires -Version 5.1
param([Parameter(Mandatory=$true)][ValidateRange(1,30)][int]$Number)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$cases = @(Import-Csv -LiteralPath "$PSScriptRoot\fixtures\business.tsv" -Delimiter "`t" -Encoding UTF8)
if ($cases.Count -ne 30) { throw 'Expected 30 test cases' }
$speaker = [System.Speech.Synthesis.SpeechSynthesizer]::new()
try {
    $voice = $speaker.GetInstalledVoices() | Where-Object {
        $_.Enabled -and $_.VoiceInfo.Culture.Name -eq 'en-US'
    } | Select-Object -First 1
    if (!$voice) { throw 'Install an offline US English speech voice' }
    $speaker.SelectVoice($voice.VoiceInfo.Name)
    $speaker.SetOutputToDefaultAudioDevice()
    $speaker.Speak($cases[$Number-1].english)
} finally {
    $speaker.Dispose()
}
