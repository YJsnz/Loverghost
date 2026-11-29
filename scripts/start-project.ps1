param(
    [ValidateRange(1, 65535)]
    [int]$Port = 8000,
    [switch]$CheckOnly,
    [switch]$Lan
)

$ErrorActionPreference = 'Stop'

$projectRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $projectRoot

# A newly opened PowerShell inherits user variables automatically. Also copy
# configured values when this script is run from a shell that predates setup.
$userEnvironment = [Environment]::GetEnvironmentVariables('User')
foreach ($entry in $userEnvironment.GetEnumerator()) {
    $name = [string]$entry.Key
    if ($name -match '^(LIFEAGENT_|DEEPSEEK_)' -and
        [string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($name, 'Process'))) {
        [Environment]::SetEnvironmentVariable($name, [string]$entry.Value, 'Process')
    }
}

$pythonPath = Join-Path $projectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonPath -PathType Leaf)) {
    throw '找不到项目虚拟环境。请先在仓库根目录完成 uv sync --locked --extra test --no-install-project。'
}

$pythonVersion = & $pythonPath -c "import sys; print('.'.join(map(str, sys.version_info[:3])))"
if ($LASTEXITCODE -ne 0 -or $pythonVersion -notmatch '^3\.12\.') {
    throw "项目虚拟环境需要 Python 3.12；当前版本：$pythonVersion"
}

$configJson = & $pythonPath -c "import json; from app.settings import load_settings; from app.providers.factory import create_model_provider; settings = load_settings(); provider = create_model_provider(settings); print(json.dumps({'provider': getattr(provider, 'provider', 'mock'), 'model_id': getattr(provider, 'model_id', 'mock-v1'), 'reasoning_effort': getattr(provider, 'reasoning_effort', 'n/a')}))" 2>$null
if ($LASTEXITCODE -ne 0) {
    throw '模型配置检查失败。请确认 provider、DeepSeek 密钥、模型 ID、价格上限及价格核实标志；密钥不会显示。'
}

$runtime = $configJson | ConvertFrom-Json
Write-Host ("当前模型：{0} / {1}；思考强度：{2}" -f $runtime.provider, $runtime.model_id, $runtime.reasoning_effort)

if ($CheckOnly) {
    Write-Host '配置检查完成；没有启动服务、迁移数据库或调用模型 API。'
    return
}

$bindAddress = '127.0.0.1'
if ($Lan) {
    $bindAddress = '0.0.0.0'
    $privateAddresses = @(
        Get-NetIPAddress -AddressFamily IPv4 -AddressState Preferred -ErrorAction SilentlyContinue |
            Where-Object { $_.IPAddress -match '^(10\.|192\.168\.|172\.(1[6-9]|2[0-9]|3[01])\.)' } |
            Select-Object -ExpandProperty IPAddress -Unique
    )
    if ($privateAddresses.Count -gt 0) {
        Write-Host ("手机可尝试访问：{0}" -f (($privateAddresses | ForEach-Object { "http://${_}:$Port/" }) -join '  '))
    } else {
        Write-Warning '没有检测到私有 IPv4 地址。请检查电脑和手机是否处于同一局域网。'
    }
    Write-Warning 'LAN 模式使用未加密 HTTP；只在可信 Wi-Fi 调试。不会自动修改 Windows 防火墙。'
}

Write-Host ("正在启动 LoverGhost，监听地址：{0}:{1}" -f $bindAddress, $Port)
Write-Host '请先完成数据库迁移和管理员初始化；启动脚本不会自动修改数据库。按 Ctrl+C 停止服务。'
& $pythonPath -m uvicorn app.main:app --host $bindAddress --port $Port --workers 1
if ($LASTEXITCODE -ne 0) {
    throw "LoverGhost 服务已退出，进程代码：$LASTEXITCODE"
}
