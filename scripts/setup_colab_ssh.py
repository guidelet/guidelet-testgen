"""Bootstrap a key-only Colab SSH server and reverse tunnel through ktoxz.

Run this file inside a Google Colab runtime.  Put the base64-encoded dedicated
tunnel key in the Colab secret ``KTOXZ_TUNNEL_KEY_B64`` first.  The key is
restricted server-side to one loopback reverse-forward port and cannot open an
interactive ktoxz shell.
"""

from __future__ import annotations

import base64
import os
import shutil
import subprocess
import time
from pathlib import Path

KTOXZ_HOST = "103.116.52.193"
KTOXZ_PORT = 53572
KTOXZ_USER = "khoi"
REMOTE_LISTEN_PORT = 22022
LOCAL_AUTHORIZED_KEY = (
    "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIM0vs9e4PApfpyrpEcDfGFSwC9f6meoNF+ukXq2S4rZK thanhkhoi448@gmail.com"
)


def run(args: list[str], **kwargs) -> subprocess.CompletedProcess:
    print("+", " ".join(args), flush=True)
    return subprocess.run(args, check=True, text=True, **kwargs)


def colab_secret(name: str) -> str:
    value = os.environ.get(name)
    if value:
        return value
    try:
        from google.colab import userdata  # type: ignore

        value = userdata.get(name)
    except Exception as exc:
        raise RuntimeError(f"Missing {name}. Add it in Colab's Secrets panel and enable notebook access.") from exc
    if not value:
        raise RuntimeError(f"Colab secret {name} is empty")
    return value


def install_packages() -> None:
    missing = [name for name in ("sshd", "autossh") if shutil.which(name) is None]
    if not missing:
        return
    env = {**os.environ, "DEBIAN_FRONTEND": "noninteractive"}
    run(["apt-get", "update", "-qq"], env=env)
    run(["apt-get", "install", "-y", "-qq", "openssh-server", "autossh"], env=env)


def write_credentials() -> tuple[Path, Path]:
    ssh = Path("/root/.ssh")
    ssh.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(ssh, 0o700)

    encoded = colab_secret("KTOXZ_TUNNEL_KEY_B64").strip()
    try:
        private = base64.b64decode(encoded, validate=True)
    except ValueError as exc:
        raise RuntimeError("KTOXZ_TUNNEL_KEY_B64 is not valid base64") from exc
    if b"BEGIN OPENSSH PRIVATE KEY" not in private:
        raise RuntimeError("The Colab secret does not contain the dedicated OpenSSH key")
    tunnel_key = ssh / "ktoxz_colab_tunnel"
    tunnel_key.write_bytes(private)
    os.chmod(tunnel_key, 0o600)

    authorized = ssh / "authorized_keys"
    authorized.write_text(LOCAL_AUTHORIZED_KEY + "\n", encoding="utf-8")
    os.chmod(authorized, 0o600)

    known_hosts = ssh / "known_hosts"
    scan = subprocess.run(
        ["ssh-keyscan", "-p", str(KTOXZ_PORT), KTOXZ_HOST],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    if scan.returncode or not scan.stdout.strip():
        raise RuntimeError(f"Could not read ktoxz host key: {scan.stderr.strip()}")
    known_hosts.write_text(scan.stdout, encoding="utf-8")
    os.chmod(known_hosts, 0o600)
    return tunnel_key, known_hosts


def start_sshd() -> str:
    Path("/run/sshd").mkdir(parents=True, exist_ok=True)
    run(["ssh-keygen", "-A"])
    config = Path("/etc/ssh/sshd_config.d/99-testgen-colab.conf")
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(
        """ListenAddress 127.0.0.1
Port 22
PermitRootLogin prohibit-password
PasswordAuthentication no
KbdInteractiveAuthentication no
PubkeyAuthentication yes
AllowTcpForwarding no
X11Forwarding no
PermitTunnel no
ClientAliveInterval 30
ClientAliveCountMax 3
""",
        encoding="utf-8",
    )
    run(["/usr/sbin/sshd", "-t"])
    subprocess.run(["pkill", "-x", "sshd"], check=False)
    run(["/usr/sbin/sshd"])
    fingerprint = subprocess.run(
        ["ssh-keygen", "-lf", "/etc/ssh/ssh_host_ed25519_key.pub"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    return fingerprint


def start_reverse_tunnel(tunnel_key: Path, known_hosts: Path) -> int:
    pid_path = Path("/tmp/testgen-colab-autossh.pid")
    if pid_path.is_file():
        try:
            old_pid = int(pid_path.read_text().strip())
            os.kill(old_pid, 15)
            time.sleep(1)
        except (OSError, ValueError):
            pass
    log_path = Path("/tmp/testgen-colab-autossh.log")
    log = log_path.open("w", encoding="utf-8")
    command = [
        "autossh",
        "-M",
        "0",
        "-N",
        "-T",
        "-o",
        "BatchMode=yes",
        "-o",
        "ExitOnForwardFailure=yes",
        "-o",
        "ServerAliveInterval=20",
        "-o",
        "ServerAliveCountMax=3",
        "-o",
        f"UserKnownHostsFile={known_hosts}",
        "-i",
        str(tunnel_key),
        "-p",
        str(KTOXZ_PORT),
        "-R",
        f"127.0.0.1:{REMOTE_LISTEN_PORT}:127.0.0.1:22",
        f"{KTOXZ_USER}@{KTOXZ_HOST}",
    ]
    process = subprocess.Popen(
        command,
        stdin=subprocess.DEVNULL,
        stdout=log,
        stderr=subprocess.STDOUT,
        start_new_session=True,
        env={**os.environ, "AUTOSSH_GATETIME": "0"},
    )
    pid_path.write_text(str(process.pid), encoding="utf-8")
    time.sleep(3)
    if process.poll() is not None:
        detail = log_path.read_text(encoding="utf-8", errors="replace")
        raise RuntimeError(f"Reverse tunnel exited early ({process.returncode}):\n{detail}")
    return process.pid


def main() -> None:
    if os.name != "posix" or not Path("/content").exists():
        print("Warning: this script is intended for a Google Colab Linux runtime.")
    if os.geteuid() != 0:
        raise RuntimeError("Run this script as root (the default Colab user)")
    install_packages()
    tunnel_key, known_hosts = write_credentials()
    fingerprint = start_sshd()
    pid = start_reverse_tunnel(tunnel_key, known_hosts)
    print("\nColab SSH tunnel is ready.")
    print(f"autossh pid: {pid}")
    print(f"Colab host fingerprint: {fingerprint}")
    print("From the Windows project directory, run:")
    print("  powershell -ExecutionPolicy Bypass -File scripts/connect_colab.ps1")
    print("Keep this Colab runtime alive; the tunnel disappears when the runtime stops.")


if __name__ == "__main__":
    main()
