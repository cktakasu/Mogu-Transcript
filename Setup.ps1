#requires -Version 5.1
param([Parameter(Mandatory=$true)][ValidateSet('Stage','Offline')][string]$Mode,
      [ValidateSet('qwen','qwen35','fugu','fugu-prices')][string]$Model = 'qwen',
      [switch]$UseLocalModels)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
function Invoke-Checked([string]$Executable, [string[]]$Arguments) {
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Executable failed ($LASTEXITCODE)" }
}
$py = '.\.venv\Scripts\python.exe'
if ($env:OS -ne 'Windows_NT') { throw 'Windows 11 x64 required' }
if (!(Test-Path $py)) { Invoke-Checked 'py' @('-3.11','-m','venv','.venv') }
Invoke-Checked $py @('-c',"import sys,platform; assert sys.version_info[:2] == (3,11) and platform.machine().upper()=='AMD64'")
$wheelDir = 'wheelhouse'
if ($Mode -eq 'Stage') {
    if (Test-Path $wheelDir) { throw 'Use a clean staging folder' }
    $requirements = if ($Model -like 'fugu*') { 'requirements-fugu-live.txt' } else { 'requirements-live.txt' }
    Invoke-Checked $py @('-m','pip','download','--only-binary=:all:','-r',$requirements,'-d',$wheelDir)
    $manifest = @(Get-ChildItem "$wheelDir\*.whl" | ForEach-Object {
        [pscustomobject]@{ file=$_.Name; sha256=(Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash }
    })
    $manifest | ConvertTo-Json | Set-Content "$wheelDir\manifest.json" -Encoding UTF8
}
# Enumerate the decoded array on Windows PowerShell 5.1 as well as PowerShell 7.
$wheels = @((Get-Content "$wheelDir\manifest.json" -Raw | ConvertFrom-Json))
if (!$wheels.Count) { throw 'Empty wheel bundle' }
$paths = foreach ($item in $wheels) {
    if ($item.file -notmatch '^[a-z0-9._+-]+\.whl$') { throw 'Unexpected wheel name' }
    $path = Join-Path $wheelDir $item.file
    if ((Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash -ne $item.sha256) { throw "Damaged wheel: $path" }
    $path
}
Invoke-Checked $py (@('-m','pip','--isolated','--disable-pip-version-check','install','--no-index','--no-deps') + $paths)
Invoke-Checked $py @('-m','pip','check')
if ($Mode -eq 'Stage' -and !$UseLocalModels) {
    Invoke-Checked $py @('-m','tools.nano','--download')
    Invoke-Checked $py @('-m','tools.translate','--model',$Model,'--download')
}
Invoke-Checked $py @('-m','tools.check_trial',$Model)
Invoke-Checked $py @('-m','unittest','discover','-s','tests')
Write-Output 'Ready for offline Windows smoke tests.'
