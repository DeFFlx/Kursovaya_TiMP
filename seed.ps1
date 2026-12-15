param([switch]$DemoOnly)
. "$PSScriptRoot\common.ps1"
Start-Transcript -Path (Join-Path $Logs 'seed.log') -Append | Out-Null
try {
    Assert-Setup
    Assert-Docker
    Invoke-Checked docker compose up -d --wait db
    Invoke-Checked $Py -m flask --app app seed-demo
    if (!$DemoOnly) { Invoke-Checked $Py -m flask --app app populate }
    Write-Host 'Учебные аккаунты созданы. Пароль находится в .env в поле DEMO_PASSWORD.'
} finally { Stop-Transcript | Out-Null }
