. "$PSScriptRoot\common.ps1"
Assert-Setup
Assert-Docker
Invoke-Checked docker compose up -d --wait db
$binding = docker compose port db 5432
if ($LASTEXITCODE -ne 0 -or ($binding -join ',').Trim() -ne '127.0.0.1:55432') {
    throw 'Проверьте публикацию порта PostgreSQL. Ожидается 127.0.0.1:55432.'
}

# Files from an earlier run must never count as evidence for this one.
$archive = Join-Path $Logs ('previous-' + [guid]::NewGuid().ToString('N'))
[IO.Directory]::CreateDirectory($archive) | Out-Null
foreach ($name in @('local.xml','tests.xml','postman.json','before.json','after.json','verified.json')) {
    $source = Join-Path $Logs $name
    if (Test-Path -LiteralPath $source -PathType Leaf) {
        Move-Item -LiteralPath $source -Destination $archive
    }
}
try {
    Invoke-Checked $Py check_run.py before
    & "$PSScriptRoot\stop.ps1"
    foreach ($name in @('web.out.log','web.err.log','worker.out.log','worker.err.log')) {
        $source = Join-Path $Logs $name
        if (Test-Path -LiteralPath $source -PathType Leaf) {
            Move-Item -LiteralPath $source -Destination $archive
        }
    }
    & "$PSScriptRoot\start.ps1"
    Invoke-Checked $Py check_run.py after
    & "$PSScriptRoot\test.ps1" -LocalOnly
    & "$PSScriptRoot\test.ps1"
    Write-Host 'Проверка коллекции Postman через Newman в папке проекта'
    Invoke-Checked $Py -m pip install --disable-pip-version-check nodejs-wheel==24.13.0
    Invoke-Checked $Py postman_check.py
    Invoke-Checked $Py check_run.py reports
    @{port=$binding; newmanExit=0; reportsChecked=$true; restartChecked=$true} |
        ConvertTo-Json | Set-Content -LiteralPath (Join-Path $Logs 'verified.json') -Encoding UTF8
} finally {
    Invoke-Checked $Py export_evidence.py -TestsOnly
}
Write-Host 'Проверки завершены. Сервер оставлен запущенным.'
