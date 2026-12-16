. "$PSScriptRoot\common.ps1"
Assert-Setup
& "$PSScriptRoot\stop.ps1"
& "$PSScriptRoot\start.ps1"
$failed = $false
try {
    & "$PSScriptRoot\test.ps1"
} catch {
    $failed = $true
    Write-Warning $_.Exception.Message
}
try {
    Write-Host 'Проверка коллекции Postman через Newman в папке проекта'
    Invoke-Checked $Py -m pip install --disable-pip-version-check nodejs-wheel==24.13.0
    Invoke-Checked $Py postman_check.py
} catch {
    Write-Warning $_.Exception.Message
    $failed = $true
} finally {
    Invoke-Checked $Py export_evidence.py -TestsOnly
}
if ($failed) {throw 'Проверьте результаты в logs. Сервер оставлен запущенным.'}
Write-Host 'Проверки завершены. Сервер оставлен запущенным.'
