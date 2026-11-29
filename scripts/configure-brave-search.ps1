$ErrorActionPreference = 'Stop'

Write-Host '启用后，只有你确认的研究问题会发送给 Brave Search；不会发送聊天记录或个人记忆。'
Write-Host '搜索可能产生费用；程序按每次 ¥0.10 预留预算，并限制每日 1 次、每月 20 次。'
Write-Host '本脚本仅设置密钥和显式启用标记，不创建账号、不调用 API，也不启动服务。'
$secureKey = Read-Host '请输入已有的 Brave Search API Key' -AsSecureString
$keyPointer = [IntPtr]::Zero
$plainKey = $null

try {
    $keyPointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureKey)
    $plainKey = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($keyPointer).Trim()
    if ([string]::IsNullOrWhiteSpace($plainKey)) {
        throw '未提供 API Key，配置未更改。'
    }

    [Environment]::SetEnvironmentVariable('BRAVE_SEARCH_API_KEY', $plainKey, 'User')
    [Environment]::SetEnvironmentVariable('LIFEAGENT_WEB_SEARCH_ENABLED', 'true', 'User')
    [Environment]::SetEnvironmentVariable('BRAVE_SEARCH_API_KEY', $plainKey, 'Process')
    [Environment]::SetEnvironmentVariable('LIFEAGENT_WEB_SEARCH_ENABLED', 'true', 'Process')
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

Write-Host 'Brave Search 已为当前用户显式启用。研究及公开资料读取仍须分别授权；此脚本没有验证密钥或访问搜索服务。'
