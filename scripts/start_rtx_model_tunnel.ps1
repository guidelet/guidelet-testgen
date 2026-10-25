param(
    [string]$HostName = 'net8.thuepcpro.vn',
    [int]$SshPort = 53167,
    [string]$User = 'ezycloudx-admin',
    [int]$LocalPort = 8080,
    [int]$RemotePort = 8001
)

$ErrorActionPreference = 'Stop'

Write-Host "Forwarding http://127.0.0.1:$LocalPort to $User@$HostName localhost:$RemotePort"
Write-Host 'Keep this process open; Ctrl+C closes the tunnel.'

& ssh.exe `
    -N `
    -o ServerAliveInterval=20 `
    -o ServerAliveCountMax=3 `
    -o ExitOnForwardFailure=yes `
    -L "127.0.0.1:${LocalPort}:127.0.0.1:${RemotePort}" `
    -p $SshPort `
    "${User}@${HostName}"
exit $LASTEXITCODE
