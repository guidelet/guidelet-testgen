[CmdletBinding()]
param(
    [string]$HostAddress = "100.102.185.58",
    [int]$Port = 8000
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"

foreach ($name in @("TESTGEN_API_KEY")) {
    if ([string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($name))) {
        throw "Set `$env:$name before starting the API."
    }
}
if (-not (Test-Path -LiteralPath $python)) {
    throw "Missing virtual environment: $python"
}

$defaults = @{
    TESTGEN_API_WORKERS = "1"
    TESTGEN_SUBMISSION_WORKERS = "8"
    TESTGEN_OLLAMA_URL = "http://127.0.0.1:11434"
    TESTGEN_OLLAMA_MODEL = "gemma4:31b-cloud"
    TESTGEN_OLLAMA_TIMEOUT = "300"
    TESTGEN_OLLAMA_MAX_TOKENS = "16384"
}
foreach ($entry in $defaults.GetEnumerator()) {
    if ([string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($entry.Key))) {
        [Environment]::SetEnvironmentVariable($entry.Key, $entry.Value, "Process")
    }
}

docker info --format "Docker {{.ServerVersion}} ({{.OSType}})"
if ($LASTEXITCODE -ne 0) {
    throw "Docker Linux engine is not ready. Open Docker Desktop first."
}

$ollama = Invoke-RestMethod `
    -Uri "$($env:TESTGEN_OLLAMA_URL.TrimEnd('/'))/api/tags" `
    -TimeoutSec 10
if ($env:TESTGEN_OLLAMA_MODEL -notin @($ollama.models.name)) {
    throw "Ollama model is unavailable: $env:TESTGEN_OLLAMA_MODEL"
}

Set-Location $root
Write-Host "Testcase API: http://${HostAddress}:$Port"
Write-Host "Keep this window open; Ctrl+C stops the API."
& $python scripts\serve_api.py --host $HostAddress --port $Port
exit $LASTEXITCODE
