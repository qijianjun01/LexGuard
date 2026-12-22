param(
    [switch]$SetupOnly,
    [switch]$Compose
)

$ErrorActionPreference = 'Stop'
$ProjectRoot = $PSScriptRoot
$Python = Join-Path $ProjectRoot '.venv\Scripts\python.exe'
$Bootstrap = Join-Path $ProjectRoot 'backend\tools\bootstrap.py'
$Requirements = Join-Path $ProjectRoot 'backend\requirements.txt'

if ($SetupOnly -and $Compose) {
    throw '请分别使用 -SetupOnly 或 -Compose。'
}

Push-Location $ProjectRoot
try {
    if (-not (Test-Path -LiteralPath $Python)) {
        if (Get-Command uv -ErrorAction SilentlyContinue) {
            & uv venv --python 3.12 (Join-Path $ProjectRoot '.venv')
        } elseif (Get-Command py -ErrorAction SilentlyContinue) {
            & py -3.12 -m venv (Join-Path $ProjectRoot '.venv')
        } else {
            throw '需要安装 uv 或 Python 3.12。'
        }
        if ($LASTEXITCODE -ne 0) { throw '创建 Python 环境失败。' }
    }
    & $Python -c 'import cryptography' 2>$null
    if ($LASTEXITCODE -ne 0) {
        if (Get-Command uv -ErrorAction SilentlyContinue) {
            & uv pip install --python $Python cryptography
        } else {
            & $Python -m pip install cryptography
        }
        if ($LASTEXITCODE -ne 0) { throw '安装证书依赖失败。' }
    }
    if ($Compose) {
        & $Python $Bootstrap configure
        if ($LASTEXITCODE -ne 0) { throw '本机配置失败。' }
        & docker compose --env-file .env up -d --build
        if ($LASTEXITCODE -ne 0) { throw 'Docker Compose 启动失败。' }
        return
    }
    & $Python $Bootstrap setup
    if ($LASTEXITCODE -ne 0) { throw '本地数据库启动失败。' }
    if ($SetupOnly) { return }
    if (Test-Path -LiteralPath $Requirements) {
        if (Get-Command uv -ErrorAction SilentlyContinue) {
            & uv pip install --python $Python -r $Requirements
        } else {
            & $Python -m pip install -r $Requirements
        }
        if ($LASTEXITCODE -ne 0) { throw '安装后端依赖失败。' }
    } else {
        throw '缺少 backend/requirements.txt。'
    }
    & $Python $Bootstrap serve
    if ($LASTEXITCODE -ne 0) { throw '后端服务已退出。' }
} finally {
    Pop-Location
}
