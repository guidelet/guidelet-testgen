[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$runtime = Join-Path $root "tmp\product-dev"
New-Item -ItemType Directory -Force -Path $runtime | Out-Null
$cloudflared = Join-Path $HOME "cloudflared.exe"
if (-not (Test-Path -LiteralPath $cloudflared)) {
    throw "cloudflared.exe is missing: $cloudflared"
}

$tunnels = @()
foreach ($entry in @(
    @{ name = "web"; origin = "http://[::1]:13000" },
    @{ name = "api"; origin = "http://127.0.0.1:18000" }
)) {
    $process = Start-Process -FilePath $cloudflared `
        -ArgumentList @("tunnel", "--no-autoupdate", "--url", $entry.origin) `
        -WorkingDirectory $root -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $runtime "$($entry.name)-tunnel.out.log") `
        -RedirectStandardError (Join-Path $runtime "$($entry.name)-tunnel.err.log")
    $tunnels += [pscustomobject]@{ name = $entry.name; id = $process.Id }
}
$tunnels | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $runtime "tunnels.json") -Encoding UTF8
$webHostname = $null
for ($attempt = 0; $attempt -lt 60; $attempt++) {
    $log = Get-Content -LiteralPath (Join-Path $runtime "web-tunnel.err.log") -Raw -ErrorAction SilentlyContinue
    if (-not $log) { $log = "" }
    $match = [regex]::Match($log, "https://([a-z0-9-]+\.trycloudflare\.com)")
    if ($match.Success) { $webHostname = $match.Groups[1].Value; break }
    Start-Sleep -Seconds 1
}
if (-not $webHostname) { throw "Web tunnel did not publish a hostname" }
$env:__VITE_ADDITIONAL_SERVER_ALLOWED_HOSTS = $webHostname
& (Join-Path $PSScriptRoot "start_remote_product_windows.ps1")
while ($true) { Start-Sleep -Seconds 30 }
