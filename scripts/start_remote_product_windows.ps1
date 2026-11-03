[CmdletBinding()]
param(
    [int]$WebPort = 13000,
    [int]$ApiPort = 18000,
    [int]$PlatformPort = 18080,
    [int]$LlmPort = 28082,
    [int]$JudgeWorkers = 8
)

$ErrorActionPreference = "Stop"
$root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$credentialPath = Join-Path $HOME ".cp-testgen-deploy-credentials.json"
if (-not (Test-Path -LiteralPath $credentialPath)) {
    $credentials = @{
        TestGenApiKey = ([guid]::NewGuid().ToString("N") + [guid]::NewGuid().ToString("N"))
        AdminPassword = ([guid]::NewGuid().ToString("N") + [guid]::NewGuid().ToString("N"))
    }
    $credentials | ConvertTo-Json | Set-Content -LiteralPath $credentialPath -Encoding UTF8
}
$credentials = Get-Content -LiteralPath $credentialPath -Raw | ConvertFrom-Json
if (-not $credentials.TestGenApiKey -or -not $credentials.AdminPassword) {
    throw "Deployment credentials are incomplete: $credentialPath"
}
$env:TESTGEN_API_KEY = $credentials.TestGenApiKey
$env:KTOXZJUDGE_ADMIN_PASSWORD = $credentials.AdminPassword
$env:KTOXZJUDGE_SECURE_COOKIES = "1"
$env:NEXT_PUBLIC_PLATFORM_API_URL = ""
$env:__VITE_ADDITIONAL_SERVER_ALLOWED_HOSTS = "judge.ktoxz.id.vn"
& (Join-Path $root "scripts\start_product_windows.ps1") `
    -WebPort $WebPort -ApiPort $ApiPort -PlatformPort $PlatformPort `
    -LlmPort $LlmPort -JudgeWorkers $JudgeWorkers
