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
        if ($Capture) {
            $archive = Join-Path $Logs ('previous-' + (Get-Date -Format 'yyyyMMdd-HHmmss-fff'))
            [IO.Directory]::CreateDirectory($archive) | Out-Null
            foreach ($name in @('tests.xml','counts.json','catalog.png','cabinet.png','submission.png','result.png','grade.png','forbidden.png','analytics.png','events.png')) {
                $source = Join-Path $Logs $name
                if (Test-Path -LiteralPath $source -PathType Leaf) {Move-Item -LiteralPath $source -Destination $archive}
            }
        }
        try {
            & $Py -m pytest -v --tb=short --junitxml=logs/tests.xml
            $result = $LASTEXITCODE
            if ($Capture) {Invoke-Checked $Py capture.py}
        } finally {
            if ($Capture) {Invoke-Checked $Py export_evidence.py}
        }
        if ($result -ne 0) {throw "Часть тестов не прошла. Код $result. См. logs\tests.xml"}
    }
} finally { $env:LIVE_JUDGE=$previous; Stop-Transcript | Out-Null }
