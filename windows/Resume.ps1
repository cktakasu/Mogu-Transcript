#requires -Version 5.1
param([switch]$PrepareOnly)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
if ($env:OS -ne 'Windows_NT') { throw 'Windows 11 x64 required' }
$py = '.\.venv\Scripts\python.exe'
function Invoke-LocalPython([string[]]$Arguments) {
    & $py @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Python failed ($LASTEXITCODE)" }
}
function Test-FuguReady {
    if (!(Test-Path -LiteralPath $py)) { return $false }
    & $py -B -m tools.check_trial fugu-prices | Out-Host
    return ($LASTEXITCODE -eq 0)
}
$env:HF_HUB_OFFLINE = '1'
$env:HF_HUB_DISABLE_TELEMETRY = '1'
$installed = $false
if (!(Test-FuguReady)) {
    Write-Host 'Local setup incomplete. Download Python packages from PyPI and missing models from Hugging Face?'
    if ((Read-Host 'Type Y to allow installation') -ne 'Y') { throw 'Offline setup required. See docs/windows-resume.md' }
    if (!(Test-Path -LiteralPath $py)) {
        & py -3.11 -m venv .venv
        if ($LASTEXITCODE -ne 0) { throw 'Install Python 3.11 x64 with py launcher' }
    }
    Invoke-LocalPython @('-c',"import sys,platform; assert sys.version_info[:2] == (3,11) and platform.machine().upper()=='AMD64'")
    Invoke-LocalPython @('-m','pip','install','--only-binary=:all:','-r','requirements-fugu-live.txt')
    Invoke-LocalPython @('-m','pip','check')
    $env:HF_HUB_OFFLINE = '0'
    try {
        $missing = @('model.safetensors','tokenizer.json','tokenizer_config.json','config.json','processor_config.json','chat_template.jinja','generation_config.json') |
            Where-Object { !(Test-Path -LiteralPath "models\nano\$_") }
        if ($missing) { Invoke-LocalPython @('-m','tools.nano','--download') }
        Invoke-LocalPython @('-m','tools.translate','--model','fugu-prices','--download')
    } finally { $env:HF_HUB_OFFLINE = '1' }
    Invoke-LocalPython @('-m','tools.check_trial','fugu-prices')
    $installed = $true
}
if ($PrepareOnly -or $installed) {
    Invoke-LocalPython @('-B','-m','unittest','discover','-s','tests')
    & "$PSScriptRoot\Test-Meeting.ps1"
}
if (!$PrepareOnly) { & "$PSScriptRoot\Preview.ps1" -Source correction -Retranslate }
