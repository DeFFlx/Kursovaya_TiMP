. "$PSScriptRoot\common.ps1"
Start-Transcript -Path (Join-Path $Logs 'start.log') -Append | Out-Null
try {
    Assert-Setup
    Assert-Docker
    Invoke-Checked docker compose up -d --wait db
    Invoke-Checked docker image inspect --format '{{.Id}}' timp52-judge:1
    Invoke-Checked $Py -m flask --app app db current
    [IO.Directory]::CreateDirectory((Join-Path $PSScriptRoot '.run')) | Out-Null
    if (Test-Path -LiteralPath '.run\stop') {Remove-Item -LiteralPath '.run\stop'}
    foreach ($part in @('worker','web')) {
        $state = ".run\$part.json"
        if (Test-Path -LiteralPath $state) {
            $saved = Get-Content -Raw -LiteralPath $state | ConvertFrom-Json
            $old = Get-Process -Id $saved.id -ErrorAction SilentlyContinue
            if ($old -and $old.StartTime.ToFileTimeUtc().ToString() -eq $saved.time) {
                Write-Host "$part уже работает."
                continue
            }
        }
        $proc = Start-Process -FilePath $Py -WorkingDirectory $PSScriptRoot -ArgumentList "-u $part.py" -WindowStyle Hidden -PassThru -RedirectStandardOutput "$Logs\$part.out.log" -RedirectStandardError "$Logs\$part.err.log"
        @{id=$proc.Id;time=$proc.StartTime.ToFileTimeUtc().ToString()} | ConvertTo-Json | Set-Content -LiteralPath $state
        Start-Sleep -Seconds 3
        if ($proc.HasExited) {throw "Ошибка запуска $part. См. logs\$part.err.log"}
    }
    $scheme = if (Select-String -LiteralPath '.env' -Pattern '^LOCAL_HTTP=1$' -Quiet) {'http'} else {'https'}
    Write-Host ("Откройте {0}://127.0.0.1:5052/" -f $scheme)
} finally { Stop-Transcript | Out-Null }
