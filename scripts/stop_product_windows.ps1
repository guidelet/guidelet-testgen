[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$statePath = Join-Path $repoRoot "tmp\product-dev\processes.json"

if (-not (Test-Path -LiteralPath $statePath)) {
    Write-Host "No product process state found; nothing to stop."
    exit 0
}

$ownedProcesses = @(Get-Content -LiteralPath $statePath -Raw | ConvertFrom-Json)
foreach ($owned in ($ownedProcesses | Sort-Object @{ Expression = { $_.name -eq "api" } })) {
    $current = Get-Process -Id $owned.id -ErrorAction SilentlyContinue
    if (-not $current) { continue }
    if ("$($current.StartTime.Ticks)" -ne "$($owned.start_ticks)") {
        Write-Warning "Skipping reused PID $($owned.id) ($($owned.name))."
        continue
    }
    & taskkill.exe /PID $owned.id /T /F 2>$null | Out-Null
}

Remove-Item -LiteralPath $statePath -Force
Write-Host "Product services stopped. Logs remain in tmp/product-dev/."
