. "$PSScriptRoot\common.ps1"
Start-Transcript -Path (Join-Path $Logs 'prepare.log') -Append | Out-Null
try {
    Write-Host 'Подготовка Python и локальных библиотек'
    if (!(Test-Path -LiteralPath $Py)) {
        $base = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe'
        if (!(Test-Path -LiteralPath $base)) { $base = 'python' }
        Invoke-Checked $base -c "import sys; assert sys.version_info[:2]==(3,12)"
        Invoke-Checked $base -m venv .venv
    }
    Invoke-Checked $Py config_init.py
    Invoke-Checked $Py -m pip install --disable-pip-version-check -r requirements.lock
    Invoke-Checked $Py -m pip check
    $vendor = Join-Path $PSScriptRoot 'app\static\vendor'
    [IO.Directory]::CreateDirectory($vendor) | Out-Null
    $digests = @{
        'bootstrap.min.css'='D85327D99C7A3EE1F9B5D0500D1370ACEA3AD2DB39C163C2F51F232BAEDBDEDE'
        'chart.umd.js'='DE315773454B6076B63990BFA05CE5155A37F71992C87D7BB5F9A2EA698697EF'
    }
    foreach ($asset in @('chart.js@4.4.9/dist/chart.umd.js','bootstrap@5.3.8/dist/css/bootstrap.min.css')) {
        $file = Join-Path $vendor (Split-Path $asset -Leaf)
        if (!(Test-Path -LiteralPath $file)) {
            Invoke-WebRequest -UseBasicParsing -Uri "https://cdn.jsdelivr.net/npm/$asset" -OutFile "$file.part"
            if ((Get-Item -LiteralPath "$file.part").Length -lt 100000) {throw "Ошибка загрузки $asset"}
            Move-Item -LiteralPath "$file.part" -Destination $file
        }
        $hash = (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash
        if ($hash -ne $digests[(Split-Path $file -Leaf)]) {throw "Контрольная сумма не совпадает. Проверьте $file"}
    }
    Assert-Docker
    Invoke-Checked docker compose up -d --wait db
    docker image inspect python:3.12-alpine --format '{{.Id}}'  | Out-Null
    if ($LASTEXITCODE -ne 0) { Invoke-Checked docker pull python:3.12-alpine }
    Write-Host 'Зависимости и PostgreSQL готовы.'
} finally { Stop-Transcript | Out-Null }

