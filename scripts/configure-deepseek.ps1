$ErrorActionPreference = 'Stop'

Write-Host '启用后，LifeAgent 的模型请求会发送本轮聊天和选中的记忆上下文到 DeepSeek，并可能产生费用。'
Write-Host '密钥只写入当前 Windows 用户环境变量，不会显示在屏幕或写入仓库文件。'
$requiredNames = @(
    'LIFEAGENT_DB',
    'LIFEAGENT_REASONING_EFFORT',
    'LIFEAGENT_MODEL_PRICES_VERIFIED',
    'DEEPSEEK_MODEL_ID',
    'DEEPSEEK_INPUT_PRICE_MICRO_CNY_PER_MILLION_TOKENS',
    'DEEPSEEK_OUTPUT_PRICE_MICRO_CNY_PER_MILLION_TOKENS'
)
$missingNames = @($requiredNames | Where-Object {
    [string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($_, 'User'))
})
if ($missingNames.Count -gt 0) {
    throw 'DeepSeek 配置不完整；请先重新打开 PowerShell 并设置仓库环境变量。'
}
$secureKey = Read-Host '请输入 DeepSeek API Key' -AsSecureString
$keyPointer = [IntPtr]::Zero
$plainKey = $null

try {
    $keyPointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureKey)
    $plainKey = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($keyPointer).Trim()
    if ([string]::IsNullOrWhiteSpace($plainKey)) {
        throw '未提供 API Key，配置未更改。'
    }

    [Environment]::SetEnvironmentVariable('DEEPSEEK_API_KEY', $plainKey, 'User')
    [Environment]::SetEnvironmentVariable('LIFEAGENT_PROVIDER', 'deepseek', 'User')
    foreach ($name in $requiredNames) {
        $value = [Environment]::GetEnvironmentVariable($name, 'User')
        [Environment]::SetEnvironmentVariable($name, $value, 'Process')
    }
    [Environment]::SetEnvironmentVariable('DEEPSEEK_API_KEY', $plainKey, 'Process')
    [Environment]::SetEnvironmentVariable('LIFEAGENT_PROVIDER', 'deepseek', 'Process')
}
finally {
    if ($keyPointer -ne [IntPtr]::Zero) {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($keyPointer)
    }
    if ($null -ne $secureKey) {
        $secureKey.Dispose()
    }
    $plainKey = $null
}

Write-Host 'DeepSeek 已配置为当前用户的主模型。请从此终端启动 LifeAgent；本脚本没有发起 API 调用。'
