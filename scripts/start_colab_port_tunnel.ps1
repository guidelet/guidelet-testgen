param(
    [Parameter(Mandatory = $true)]
    [int]$RemotePort,

    [int]$LocalPort = 0,
    [string]$Session = 'testgen',
    [string]$Distro = 'Ubuntu',
    [string]$ColabCli = '/home/user/.venvs/colab-cli/bin/colab',
    [string]$Identity = '/home/user/.ssh/colab_testgen'
)

$ErrorActionPreference = 'Stop'
if ($LocalPort -eq 0) {
    $LocalPort = $RemotePort
}

$proxyCommand = "$ColabCli --auth oauth2 ssh --proxy-mode -s $Session -i $Identity"
$forward = "127.0.0.1:${LocalPort}:127.0.0.1:${RemotePort}"

Write-Host "Forwarding Windows/WSL localhost:$LocalPort to Colab localhost:$RemotePort"
Write-Host 'Keep this process open; Ctrl+C closes the tunnel.'

& wsl.exe -d $Distro -- ssh `
    -N `
    -i $Identity `
    -o "ProxyCommand=$proxyCommand" `
    -o StrictHostKeyChecking=no `
    -o UserKnownHostsFile=/dev/null `
    -o LogLevel=ERROR `
    -o ExitOnForwardFailure=yes `
    -o ServerAliveInterval=20 `
    -o ServerAliveCountMax=3 `
    -L $forward `
    root@colab-runtime
exit $LASTEXITCODE
