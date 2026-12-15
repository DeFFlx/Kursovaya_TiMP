. "$PSScriptRoot\common.ps1"
& "$PSScriptRoot\prepare.ps1"
Start-Transcript -Path (Join-Path $Logs 'setup.log') -Append | Out-Null
try {
    Write-Host 'Сборка образа проверки и применение миграций'
    Invoke-Checked docker build -t timp52-judge:1 .
    Invoke-Checked $Py -m flask --app app db upgrade
    Invoke-Checked $Py -m flask --app app init-db
    Invoke-Checked $Py -m flask --app app db check
    Write-Host 'Схема готова. Для демонстрации выполните seed.ps1 и start.ps1.'
} finally { Stop-Transcript | Out-Null }
