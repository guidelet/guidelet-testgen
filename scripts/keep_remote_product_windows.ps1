[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$runtime = Join-Path $root 'tmp\product-dev'
$log = Join-Path $runtime 'watchdog.log'
New-Item -ItemType Directory -Force -Path $runtime | Out-Null

while ($true) {
    $healthy = $false
    try {
        $response = Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:18000/healthz' -TimeoutSec 5
        $healthy = $response.StatusCode -eq 200
    } catch { }

    if (-not $healthy) {
        try {
            $state = Join-Path $runtime 'processes.json'
            if (Test-Path -LiteralPath $state) {
                & (Join-Path $PSScriptRoot 'stop_product_windows.ps1') | Out-Null
            }
            & (Join-Path $PSScriptRoot 'start_remote_product_windows.ps1') | Out-Null
            "$(Get-Date -Format o) Product started" | Add-Content -LiteralPath $log
        } catch {
            "$(Get-Date -Format o) Start failed: $($_.Exception.Message)" | Add-Content -LiteralPath $log
        }
    }
    Start-Sleep -Seconds 15
}
