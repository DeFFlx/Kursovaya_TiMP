. "$PSScriptRoot\common.ps1"
Start-Transcript -Path (Join-Path $Logs 'stop.log') -Append | Out-Null
try {
    if (Test-Path -LiteralPath '.run') {
        Set-Content -LiteralPath '.run\stop' -Value 'stop'
        foreach ($part in @('web','worker')) {
            $state = ".run\$part.json"
            if (!(Test-Path -LiteralPath $state)) {continue}
            $saved = Get-Content -Raw -LiteralPath $state | ConvertFrom-Json
            $old = Get-Process -Id $saved.id -ErrorAction SilentlyContinue
            if ($old -and $old.StartTime.ToFileTimeUtc().ToString() -eq $saved.time) {
                if (!$old.WaitForExit(150000)) {throw "Процесс $part ещё занят. Повторите остановку позднее."}
            }
            Remove-Item -LiteralPath $state
        }
    }
    Assert-Docker
    Invoke-Checked docker compose stop db
    Write-Host 'Компоненты остановлены. Том PostgreSQL сохранён.'
} finally {Stop-Transcript | Out-Null}
