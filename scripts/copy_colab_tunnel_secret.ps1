$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$key = Join-Path $root 'tmp\colab_reverse_tunnel'
if (-not (Test-Path -LiteralPath $key)) {
    throw "Dedicated tunnel key not found: $key"
}
$bytes = [System.IO.File]::ReadAllBytes($key)
$encoded = [Convert]::ToBase64String($bytes)
Set-Clipboard -Value $encoded
Write-Output 'Copied KTOXZ_TUNNEL_KEY_B64 to the clipboard.'
Write-Output 'Paste it into Colab Secrets, enable notebook access, then clear the clipboard.'
