[CmdletBinding()]
param(
    [ValidateRange(1, 65535)][int]$WebPort = 3000,
    [ValidateRange(1, 65535)][int]$ApiPort = 8000,
    [ValidateRange(1, 65535)][int]$PlatformPort = 8080,
    [ValidateRange(1, 65535)][int]$LlmPort = 8082,
    [ValidateRange(1, 32)][int]$JudgeWorkers = 8
)

$ErrorActionPreference = "Stop"
if ([string]::IsNullOrWhiteSpace($env:TESTGEN_API_KEY)) {
    throw "Set `$env:TESTGEN_API_KEY before starting the product services."
}
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$python = Join-Path $repoRoot ".venv\Scripts\python.exe"
$node = "C:\Program Files\nodejs\node.exe"
$npm = "C:\Program Files\nodejs\npm.cmd"
$runtime = Join-Path $repoRoot "tmp\product-dev"
$statePath = Join-Path $runtime "processes.json"

foreach ($required in @(
    $python,
    $node,
    $npm,
    (Join-Path $repoRoot "apps\platform\node_modules"),
    (Join-Path $repoRoot "apps\web\node_modules")
)) {
    if (-not (Test-Path -LiteralPath $required)) {
        throw "Missing dependency: $required. Follow README.md setup first."
    }
}

if (Test-Path -LiteralPath $statePath) {
    $live = @((Get-Content -LiteralPath $statePath -Raw | ConvertFrom-Json) | Where-Object {
        Get-Process -Id $_.id -ErrorAction SilentlyContinue
    })
    if ($live.Count) {
        throw "Product services already appear to be running. Use scripts/stop_product_windows.ps1 first."
    }
}

foreach ($port in @($WebPort, $ApiPort, $PlatformPort, $LlmPort)) {
    if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) {
        throw "Port $port is already in use. Stop the existing service before starting this product stack."
    }
}

New-Item -ItemType Directory -Force -Path $runtime | Out-Null
$env:TESTGEN_ROOT = $repoRoot
$env:PYTHON_BIN = $python
$env:TESTGEN_API_URL = "http://127.0.0.1:$ApiPort"
$env:PLATFORM_PORT = "$PlatformPort"
$env:PLATFORM_JUDGE_WORKERS = "$JudgeWorkers"
$env:TESTGEN_SUBMISSION_WORKERS = "$JudgeWorkers"
$env:LLM_PORT = "$LlmPort"
$env:WEB_ORIGIN = "http://127.0.0.1:$WebPort,http://localhost:$WebPort"
$env:NEXT_PUBLIC_PLATFORM_API_URL = ""
$env:NEXT_PUBLIC_PLATFORM_PORT = "$PlatformPort"

$processes = @()
try {
    $api = Start-Process -FilePath $python `
        -ArgumentList @("scripts\serve_api.py", "--host", "127.0.0.1", "--port", "$ApiPort") `
        -WorkingDirectory $repoRoot -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $runtime "api.out.log") `
        -RedirectStandardError (Join-Path $runtime "api.err.log")
    $processes += [pscustomobject]@{ name = "api"; id = $api.Id; start_ticks = "$($api.StartTime.Ticks)" }

    $platform = Start-Process -FilePath $node `
        -ArgumentList @("scripts\dev-services.mjs") `
        -WorkingDirectory (Join-Path $repoRoot "apps\platform") -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $runtime "platform.out.log") `
        -RedirectStandardError (Join-Path $runtime "platform.err.log")
    $processes += [pscustomobject]@{ name = "platform"; id = $platform.Id; start_ticks = "$($platform.StartTime.Ticks)" }

    $web = Start-Process -FilePath $npm `
        -ArgumentList @("run", "dev", "--", "--host", "127.0.0.1", "--port", "$WebPort") `
        -WorkingDirectory (Join-Path $repoRoot "apps\web") -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $runtime "web.out.log") `
        -RedirectStandardError (Join-Path $runtime "web.err.log")
    $processes += [pscustomobject]@{ name = "web"; id = $web.Id; start_ticks = "$($web.StartTime.Ticks)" }

    $processes | ConvertTo-Json | Set-Content -LiteralPath $statePath -Encoding UTF8

    $checks = @(
        @{ name = "TestGen API"; url = "http://127.0.0.1:$ApiPort/healthz" },
        @{ name = "KtoxzJudge API"; url = "http://127.0.0.1:$PlatformPort/healthz" },
        @{ name = "Web"; url = "http://localhost:$WebPort/" }
    )
    foreach ($check in $checks) {
        $ready = $false
        for ($attempt = 0; $attempt -lt 40; $attempt++) {
            try {
                $response = Invoke-WebRequest -UseBasicParsing $check.url -TimeoutSec 2
                if ($response.StatusCode -lt 500) { $ready = $true; break }
            } catch {
                Start-Sleep -Milliseconds 500
            }
        }
        if (-not $ready) { throw "$($check.name) did not become ready. Inspect $runtime." }
    }
} catch {
    foreach ($owned in $processes) {
        & taskkill.exe /PID $owned.id /T /F 2>$null | Out-Null
    }
    if (Test-Path -LiteralPath $statePath) {
        Remove-Item -LiteralPath $statePath -Force
    }
    throw
}

Write-Host "Product stack is ready:"
Write-Host "  Web:      http://localhost:$WebPort"
Write-Host "  TestGen:  http://127.0.0.1:$ApiPort/docs"
Write-Host "  Platform: http://127.0.0.1:$PlatformPort/healthz"
Write-Host "  Judge workers: $JudgeWorkers per submission queue"
Write-Host "Stop with: powershell -ExecutionPolicy Bypass -File scripts/stop_product_windows.ps1"
