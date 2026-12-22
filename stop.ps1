$ErrorActionPreference = 'Stop'
$ProjectRoot = $PSScriptRoot
$Python = Join-Path $ProjectRoot '.venv\Scripts\python.exe'
$Bootstrap = Join-Path $ProjectRoot 'backend\tools\bootstrap.py'
$PidFile = Join-Path $ProjectRoot '.local\api.pid'

if (-not (Test-Path -LiteralPath $Python)) {
    throw '找不到项目 Python 环境。'
}
if (Test-Path -LiteralPath $PidFile) {
    $ApiProcessId = 0
    $PidText = (Get-Content -LiteralPath $PidFile -Raw).Trim()
    if ([int]::TryParse($PidText, [ref]$ApiProcessId)) {
        $ApiProcess = Get-CimInstance Win32_Process -Filter "ProcessId = $ApiProcessId" -ErrorAction SilentlyContinue
        $ExpectedKey = Join-Path $ProjectRoot '.local\key.pem'
        if ($ApiProcess -and $ApiProcess.CommandLine -and
            $ApiProcess.CommandLine.Contains('lexguard.api:app') -and
            $ApiProcess.CommandLine.Contains($ExpectedKey)) {
            Stop-Process -Id $ApiProcessId -ErrorAction Stop
            Write-Host 'LexGuard 后端已停止。'
        }
    }
}
& $Python $Bootstrap stop
if ($LASTEXITCODE -ne 0) { throw '本地数据库停止失败。' }
