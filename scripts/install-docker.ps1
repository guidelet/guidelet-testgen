param(
    [string]$InstallDir = "",
    [string]$Branch = "Standard",
    [switch]$Gpu
)

$ErrorActionPreference = "Stop"
$repoUrl = "https://github.com/ktoxz/CPTestcaseGenerator.git"

if (-not $InstallDir) {
    $localRepo = if ($PSScriptRoot) { Split-Path $PSScriptRoot -Parent } else { $null }
    if ($localRepo -and (Test-Path (Join-Path $localRepo ".git"))) {
        $InstallDir = $localRepo
    } else {
        $InstallDir = Join-Path (Get-Location) "CPTestcaseGenerator"
    }
}

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw "Docker Desktop is required. Install it from https://docs.docker.com/desktop/ and run this script again."
}
docker info *> $null
if ($LASTEXITCODE -ne 0) {
    throw "Docker Desktop is installed but the Linux engine is not running. Start Docker Desktop and run this script again."
}

if (-not (Test-Path (Join-Path $InstallDir ".git"))) {
    if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
        throw "Git is required to download the repository."
    }
    git clone --branch $Branch $repoUrl $InstallDir
}

Push-Location $InstallDir
try {
    $compose = @("compose", "-f", "compose.yaml")
    if ($Gpu) { $compose += @("-f", "compose.gpu.yaml") }
    $compose += @("up", "-d", "--build", "--wait")
    & docker @compose
    if ($LASTEXITCODE -ne 0) { throw "docker compose failed" }
    Write-Host ""
    Write-Host "Testcase API: http://localhost:8000/v1/jobs"
    Write-Host "Swagger UI:    http://localhost:8000/docs"
}
finally {
    Pop-Location
}
