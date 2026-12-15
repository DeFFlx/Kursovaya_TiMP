. "$PSScriptRoot\common.ps1"
& "$PSScriptRoot\setup.ps1"
& "$PSScriptRoot\seed.ps1"
& "$PSScriptRoot\start.ps1"
& "$PSScriptRoot\test.ps1" -Capture
Write-Host 'Проверка завершена. Отчёт и снимки в project\logs. Приложение оставлено запущенным.'
