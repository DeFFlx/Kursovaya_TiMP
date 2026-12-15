param([switch]$LocalOnly,[switch]$Capture)
. "$PSScriptRoot\common.ps1"
Start-Transcript -Path (Join-Path $Logs 'test.log') -Append | Out-Null
$previous = $env:LIVE_JUDGE
try {
    Assert-Setup
    if ($LocalOnly) {
        Invoke-Checked $Py -m pytest -q tests/test_local.py --junitxml=logs/local.xml
    } else {
        Assert-Docker
        Invoke-Checked docker compose up -d --wait db
        Invoke-Checked docker image inspect --format '{{.Id}}' timp52-judge:1
        $env:LIVE_JUDGE='1'
        & $Py -m pytest -v --tb=short --junitxml=logs/tests.xml
        $result = $LASTEXITCODE
        if ($Capture) {Invoke-Checked $Py capture.py}
        if ($result -ne 0) {throw "Часть тестов не прошла. Код $result. См. logs\tests.xml"}
    }
} finally { $env:LIVE_JUDGE=$previous; Stop-Transcript | Out-Null }
