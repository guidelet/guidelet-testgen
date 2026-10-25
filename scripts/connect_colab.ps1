param(
    [string]$Session = 'testgen',
    [string]$Distro = 'Ubuntu',
    [string]$ColabCli = '/home/user/.venvs/colab-cli/bin/colab',
    [string]$Identity = '/home/user/.ssh/colab_testgen'
)

$ErrorActionPreference = 'Stop'

& wsl.exe -d $Distro -- test -x $ColabCli
if ($LASTEXITCODE -ne 0) {
    throw "Colab CLI was not found at $ColabCli in WSL distro $Distro."
}

# Colab CLI starts OpenSSH with a WebSocket ProxyCommand. The SSH public key is
# sent only for this connection; the private key remains inside WSL.
& wsl.exe -d $Distro -- $ColabCli --auth oauth2 ssh `
    -s $Session `
    -i $Identity
exit $LASTEXITCODE
