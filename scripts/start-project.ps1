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

$databasePath = [Environment]::GetEnvironmentVariable('LIFEAGENT_DB', 'Process')
if ([string]::IsNullOrWhiteSpace($databasePath)) {
    $databasePath = Join-Path $projectRoot 'data\loverghost.db'
} elseif (-not [IO.Path]::IsPathRooted($databasePath)) {
    $databasePath = Join-Path $projectRoot $databasePath
}
$schemaJson = & $pythonPath (Join-Path $PSScriptRoot 'check-db-schema.py') $databasePath
if ($LASTEXITCODE -ne 0) {
    throw '无法只读检查本机数据库版本；请确认数据库文件有效且未被其他程序独占。'
}
$schema = $schemaJson | ConvertFrom-Json
if (-not $schema.exists) {
    throw "找不到数据库：$databasePath。首次启动前请先执行 migrate 并初始化管理员。"
}
if ([int]$schema.version -lt [int]$schema.required) {
    $backupPath = Join-Path $projectRoot ("data\loverghost-before-migration-{0}.lgb" -f (Get-Date -Format 'yyyyMMdd-HHmmss'))
    Write-Host ("数据库 schema v{0}，当前程序要求 v{1}。已阻止启动。" -f $schema.version, $schema.required) -ForegroundColor Yellow
    Write-Host '请确认旧服务已停止，然后先运行备份命令（会隐藏提示输入备份口令）：'
    Write-Host ("  .\.venv\Scripts\python.exe -m app.cli backup --db `"{0}`" --output `"{1}`"" -f $databasePath, $backupPath)
    Write-Host '备份完成后再运行迁移：'
    Write-Host ("  .\.venv\Scripts\python.exe -m app.cli migrate --db `"{0}`"" -f $databasePath)
    throw '数据库版本不匹配，已拒绝启动。'
}
if ([int]$schema.version -gt [int]$schema.required) {
    throw "数据库 schema v$($schema.version) 高于当前程序支持的 v$($schema.required)，请更新程序。"
}
Write-Host ("数据库 schema：v{0}（已匹配）" -f $schema.version)

if ($CheckOnly) {
    Write-Host '配置与数据库版本检查完成；没有启动服务、迁移数据库或调用模型 API。'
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
