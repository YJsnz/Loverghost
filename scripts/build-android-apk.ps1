param()

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$androidRoot = Join-Path $projectRoot 'mobile\android'
$jdkRoot = Join-Path $projectRoot '.local\android-toolchain\jdk-17'
$sdkRoot = Join-Path $projectRoot '.local\android-sdk'
$sdkManager = Join-Path $sdkRoot 'cmdline-tools\latest\bin\sdkmanager.bat'
$platformJar = Join-Path $sdkRoot 'platforms\android-36\android.jar'
$buildTools = Join-Path $sdkRoot 'build-tools\35.0.0'
$licenseFile = Join-Path $sdkRoot 'licenses\android-sdk-license'

if (-not (Test-Path -LiteralPath (Join-Path $jdkRoot 'bin\java.exe') -PathType Leaf)) {
    throw "未找到项目本地 JDK 17：$jdkRoot"
}
if (-not (Test-Path -LiteralPath $sdkManager -PathType Leaf)) {
    throw "未找到 Android SDK 命令行工具：$sdkManager"
}
if (-not (Test-Path -LiteralPath $licenseFile -PathType Leaf)) {
    Write-Host '尚未记录 Android SDK 许可证接受状态。请由你本人阅读并接受许可，然后安装所需组件：' -ForegroundColor Yellow
    Write-Host "  `$env:JAVA_HOME = '$jdkRoot'"
    Write-Host "  `$env:ANDROID_HOME = '$sdkRoot'"
    Write-Host "  & '$sdkManager' --licenses"
    Write-Host "  & '$sdkManager' 'platforms;android-36' 'build-tools;35.0.0' 'platform-tools'"
    throw '等待人工完成 Android SDK 许可确认和组件安装；本脚本没有替你接受许可。'
}
if (-not (Test-Path -LiteralPath $platformJar -PathType Leaf) -or
    -not (Test-Path -LiteralPath (Join-Path $buildTools 'aapt2.exe') -PathType Leaf)) {
    Write-Host 'Android SDK 许可目录已存在，但构建平台未安装。所需组件：platforms;android-36、build-tools;35.0.0、platform-tools。'
    Write-Host "  & '$sdkManager' 'platforms;android-36' 'build-tools;35.0.0' 'platform-tools'"
    throw 'SDK 组件缺失；完成安装后重新运行本脚本。'
}

$env:JAVA_HOME = $jdkRoot
$env:ANDROID_HOME = $sdkRoot
$env:ANDROID_SDK_ROOT = $sdkRoot
$env:PATH = (Join-Path $jdkRoot 'bin') + ';' + $env:PATH

Push-Location $androidRoot
try {
    & .\gradlew.bat --no-daemon assembleDebug testDebugUnitTest
    if ($LASTEXITCODE -ne 0) {
        throw "Gradle APK build or unit tests failed with exit code $LASTEXITCODE"
    }
} finally {
    Pop-Location
}

$apkPath = Join-Path $androidRoot 'app\build\outputs\apk\debug\app-debug.apk'
if (-not (Test-Path -LiteralPath $apkPath -PathType Leaf)) {
    throw "Gradle completed without producing the expected APK: $apkPath"
}
Write-Host "APK 已生成：$apkPath" -ForegroundColor Green
