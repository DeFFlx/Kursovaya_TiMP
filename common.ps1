$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$env:PYTHONUTF8 = '1'
$Py = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
$Logs = Join-Path $PSScriptRoot 'logs'
[IO.Directory]::CreateDirectory($Logs) | Out-Null
function Invoke-Checked {
    param([string]$Tool, [Parameter(ValueFromRemainingArguments=$true)][string[]]$Params)
    & $Tool @Params
    if ($LASTEXITCODE -ne 0) { throw "Сбой $Tool (код $LASTEXITCODE). См. журнал в logs." }
}
function Assert-Docker {
    Get-Command docker -ErrorAction Stop | Out-Null
    Invoke-Checked docker compose version
    Invoke-Checked docker info --format '{{.ServerVersion}}'
}
function Assert-Setup {
    if (!(Test-Path -LiteralPath $Py) -or !(Test-Path -LiteralPath '.env')) {throw 'Выполните setup.ps1'}
}
