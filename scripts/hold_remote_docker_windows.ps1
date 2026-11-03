$ErrorActionPreference = "Stop"
docker desktop start
if ($LASTEXITCODE -ne 0) { throw "Docker Desktop could not start" }
for ($attempt = 0; $attempt -lt 90; $attempt++) {
    docker info --format "{{.ServerVersion}} {{.OSType}}" 2>$null
    if ($LASTEXITCODE -eq 0) { break }
    Start-Sleep -Seconds 1
}
if ($LASTEXITCODE -ne 0) { throw "Docker engine did not become ready" }
Write-Output "Docker engine is ready. Keep this SSH session open."
while ($true) { Start-Sleep -Seconds 30 }
