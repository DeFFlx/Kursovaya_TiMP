. "$PSScriptRoot\common.ps1"
Assert-Setup
Assert-Docker
$reply = Read-Host 'Удалить ВСЕ учебные данные проекта timp-lab52, включая ручные сдачи? Введите RESET LAB52'
if ($reply -cne 'RESET LAB52') { Write-Host 'Отменено.'; return }
& "$PSScriptRoot\stop.ps1"
Start-Transcript -Path (Join-Path $Logs 'reset.log') -Append | Out-Null
try {
    $projectName = docker compose config --format json | ConvertFrom-Json | Select-Object -ExpandProperty name
    if ($LASTEXITCODE -ne 0 -or $projectName -ne 'timp-lab52') {throw 'Неверный проект Compose'}
    $volume = docker volume inspect timp-lab52_pgdata | ConvertFrom-Json
    if ($LASTEXITCODE -ne 0 -or $volume.Labels.'com.docker.compose.project' -ne 'timp-lab52' -or $volume.Labels.'com.docker.compose.volume' -ne 'pgdata') {throw 'Не подтверждена принадлежность тома'}
    Invoke-Checked docker compose down
    Invoke-Checked docker volume rm timp-lab52_pgdata
    Write-Host 'Данные удалены. Для повторной инициализации запустите setup.ps1, seed.ps1 и start.ps1.'
} finally { Stop-Transcript | Out-Null }
