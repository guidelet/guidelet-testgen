[CmdletBinding()]
param(
    [ValidateRange(1, 100)][int]$OracleLimit = 20
)

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    throw "Missing Python environment: $python"
}
if (-not (Test-Path -LiteralPath (Join-Path $root 'config\evaluation_holdout_50.json'))) {
    throw 'Frozen 50-problem manifest is missing.'
}

try {
    $tags = Invoke-RestMethod -Uri 'http://127.0.0.1:11434/api/tags' -TimeoutSec 5
} catch {
    throw 'Local Ollama is unavailable at http://127.0.0.1:11434. Start Ollama on this computer.'
}
if ('gemma4:31b-cloud' -notin @($tags.models | ForEach-Object { $_.name })) {
    throw 'gemma4:31b-cloud is not available in local Ollama. Run: ollama pull gemma4:31b-cloud'
}
$dockerVersion = & docker info --format '{{.ServerVersion}} {{.OSType}}' 2>$null
if ($LASTEXITCODE -ne 0 -or $dockerVersion -notmatch 'linux') {
    throw 'Local Docker Desktop Linux engine is unavailable. Start Docker Desktop on this computer.'
}

$outputRoot = Join-Path $root 'output-gemma4'
New-Item -ItemType Directory -Force -Path $outputRoot | Out-Null
$runName = 'holdout-50-' + (Get-Date -Format 'yyyyMMdd-HHmmss-fff')
$runOutput = Join-Path $outputRoot $runName
New-Item -ItemType Directory -Path $runOutput -ErrorAction Stop | Out-Null

Push-Location $root
try {
    Write-Host "50-problem batch output: $runOutput"
    & $python main.py --evaluation-holdout --model ollama `
        --ollama-model gemma4:31b-cloud --ollama-url http://127.0.0.1:11434 `
        --no-llm-fallback --judge local --oracle --oracle-host ktoxz `
        --oracle-limit $OracleLimit --min-total-cases 18 `
        --output $runOutput
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
