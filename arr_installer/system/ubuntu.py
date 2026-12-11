"""Debian/Ubuntu Server provisioning: packages, Docker Engine, user/GID & GPU detection."""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
from dataclasses import dataclass
from pathlib import Path

from rich.console import Console


@dataclass
class SystemInfo:
    """Detected host system capabilities and defaults."""

    os_pretty_name: str
    codename: str
    distro_id: str
    default_user: str
    default_uid: int
    default_gid: int
    timezone: str
    has_dri: bool
    render_gid: int | None
    video_gid: int | None
    primary_ip: str
    hostname: str


def run_cmd(
    cmd: list[str],
    *,
    check: bool = True,
    capture: bool = False,
    timeout: int | None = None,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run a subprocess command cleanly with consistent defaults."""
    merged_env = os.environ.copy()
    if env:
        merged_env.update(env)
    return subprocess.run(
        cmd,
        check=check,
        capture_output=capture,
        text=True,
        timeout=timeout,
        env=merged_env,
    )


def _read_os_release() -> dict[str, str]:
    info: dict[str, str] = {}
    path = Path("/etc/os-release")
    if not path.exists():
        return info
    for line in path.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            info[k.strip()] = v.strip().strip('"')
    return info


def _detect_primary_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def _detect_timezone() -> str:
    tz_file = Path("/etc/timezone")
    if tz_file.exists():
        val = tz_file.read_text(encoding="utf-8").strip()
        if val:
            return val
    try:
        res = run_cmd(
            ["timedatectl", "show", "-p", "Timezone", "--value"],
            check=False,
            capture=True,
            timeout=5,
        )
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.strip()
    except OSError:
        pass
    return "Etc/UTC"


def _get_group_gid(name: str) -> int | None:
    import grp

    try:
        return grp.getgrnam(name).gr_gid
    except KeyError:
        return None


def detect_system_info() -> SystemInfo:
    """Inspect host OS, invoking user, timezone, GPU devices, and IP address."""
    import pwd

    os_rel = _read_os_release()
    sudo_user = os.environ.get("SUDO_USER") or os.environ.get("USER") or "root"
    try:
        pw = pwd.getpwnam(sudo_user)
        uid, gid = pw.pw_uid, pw.pw_gid
    except KeyError:
        uid, gid = 1000, 1000

    # If invoked directly as root without SUDO_USER, prefer first regular UID 1000 user if present
    if uid == 0:
        try:
            pw1000 = pwd.getpwuid(1000)
            sudo_user, uid, gid = pw1000.pw_name, pw1000.pw_uid, pw1000.pw_gid
        except KeyError:
            uid, gid = 1000, 1000

    has_dri = Path("/dev/dri/renderD128").exists() or Path("/dev/dri/card0").exists()
    render_gid = _get_group_gid("render") if has_dri else None
    video_gid = _get_group_gid("video") if has_dri else None

    return SystemInfo(
        os_pretty_name=os_rel.get("PRETTY_NAME", "Ubuntu Server"),
        codename=os_rel.get("VERSION_CODENAME", "resolute"),
        distro_id=os_rel.get("ID", "ubuntu").lower(),
        default_user=sudo_user,
        default_uid=uid,
        default_gid=gid,
        timezone=_detect_timezone(),
        has_dri=has_dri,
        render_gid=render_gid,
        video_gid=video_gid,
        primary_ip=_detect_primary_ip(),
        hostname=socket.gethostname(),
    )


def ensure_system_packages(console: Console, *, dry_run: bool = False) -> None:
    """Install prerequisite apt packages (NFS, SMB, rsync, curl, ca-certificates)."""
    packages = [
        "ca-certificates",
        "curl",
        "gnupg",
        "nfs-common",
        "smbclient",
        "cifs-utils",
        "rsync",
        "acl",
    ]
    missing = []
    for pkg in packages:
        res = run_cmd(["dpkg", "-s", pkg], check=False, capture=True)
        if res.returncode != 0:
            missing.append(pkg)

    if not missing:
        console.print("[green]✓[/green] System prerequisites already installed.")
        return

    console.print(f"Installing system packages: {', '.join(missing)}")
    if dry_run:
        console.print("[dim](dry-run) Skipping apt-get install.[/dim]")
        return

    env = {"DEBIAN_FRONTEND": "noninteractive"}
    run_cmd(["apt-get", "update", "-qq"], env=env)
    run_cmd(["apt-get", "install", "-y", "-qq", *missing], env=env)
    console.print("[green]✓[/green] System prerequisites installed.")


def compose_argv() -> list[str] | None:
    """Return the available Docker Compose v2 command prefix, if any."""
    if shutil.which("docker"):
        res = run_cmd(["docker", "compose", "version"], check=False, capture=True)
        if res.returncode == 0:
            return ["docker", "compose"]

    # Debian ships Compose v2 as a standalone `docker-compose` binary
    if shutil.which("docker-compose"):
        res = run_cmd(["docker-compose", "version"], check=False, capture=True)
        output = (res.stdout or "").lower()
        if res.returncode == 0 and ("version v2" in output or "version 2." in output):
            return ["docker-compose"]
    return None


def compose_command() -> list[str]:
    """Return the Docker Compose v2 command prefix or raise if unavailable."""
    command = compose_argv()
    if command is None:
        raise RuntimeError("Docker Compose v2 is required but was not found.")
    return command


def is_docker_installed() -> bool:
    """Return True if Docker Engine and Docker Compose v2 are both available."""
    return shutil.which("docker") is not None and compose_argv() is not None


def ensure_docker_installed(
    console: Console,
    *,
    codename: str = "resolute",
    distro_id: str = "ubuntu",
    username: str | None = None,
    dry_run: bool = False,
) -> None:
    """Install Docker Engine & Compose v2 (official repo with distro fallback)."""
    if is_docker_installed():
        console.print("[green]✓[/green] Docker Engine & Compose v2 already installed.")
        _ensure_docker_service_and_group(console, username=username, dry_run=dry_run)
        return

    console.print("Installing Docker Engine and Docker Compose v2...")
    if dry_run:
        console.print("[dim](dry-run) Skipping Docker installation.[/dim]")
        return

    env = {"DEBIAN_FRONTEND": "noninteractive"}
    official_ok = _try_install_official_docker(codename, distro_id, env)
    if not official_ok:
        fallback_packages = (
            ["docker.io", "docker-compose"]
            if distro_id == "debian"
            else ["docker.io", "docker-compose-v2"]
        )
        console.print(
            "[yellow]![/yellow] Official Docker repo unavailable for this codename; "
            f"falling back to distro packages ({' + '.join(fallback_packages)})."
        )
        run_cmd(["apt-get", "update", "-qq"], env=env)
        run_cmd(
            ["apt-get", "install", "-y", "-qq", *fallback_packages],
            env=env,
        )

    _ensure_docker_service_and_group(console, username=username, dry_run=dry_run)
    console.print("[green]✓[/green] Docker Engine & Compose v2 ready.")


def _try_install_official_docker(
    codename: str, distro_id: str, env: dict[str, str]
) -> bool:
    """Attempt installing docker-ce from download.docker.com for the host distro."""
    repo_distro = "debian" if distro_id == "debian" else "ubuntu"
    repo_url = f"https://download.docker.com/linux/{repo_distro}"
    try:
        probe = run_cmd(
            [
                "curl",
                "-fsSI",
                f"{repo_url}/dists/{codename}/Release",
            ],
            check=False,
            capture=True,
            timeout=10,
        )
        if probe.returncode != 0:
            return False

        keyrings_dir = Path("/etc/apt/keyrings")
        keyrings_dir.mkdir(parents=True, exist_ok=True)
        gpg_path = keyrings_dir / "docker.asc"
        run_cmd(
            [
                "curl",
                "-fsSL",
                f"{repo_url}/gpg",
                "-o",
                str(gpg_path),
            ]
        )
        gpg_path.chmod(0o644)

        arch = run_cmd(["dpkg", "--print-architecture"], capture=True).stdout.strip()
        sources_file = Path("/etc/apt/sources.list.d/docker.sources")
        sources_file.write_text(
            "Types: deb\n"
            f"URIs: {repo_url}\n"
            f"Suites: {codename}\n"
            "Components: stable\n"
            f"Architectures: {arch}\n"
            f"Signed-By: {gpg_path}\n",
            encoding="utf-8",
        )
        run_cmd(["apt-get", "update", "-qq"], env=env)
        run_cmd(
            [
                "apt-get",
                "install",
                "-y",
                "-qq",
                "docker-ce",
                "docker-ce-cli",
                "containerd.io",
                "docker-buildx-plugin",
                "docker-compose-plugin",
            ],
            env=env,
        )
        return True
    except (subprocess.SubprocessError, OSError):
        return False


def _ensure_docker_service_and_group(
    console: Console, *, username: str | None, dry_run: bool
) -> None:
    if dry_run:
        return
    import pwd

    run_cmd(["systemctl", "enable", "--now", "docker"], check=False, capture=True)
    if username and username != "root":
        try:
            pwd.getpwnam(username)
            run_cmd(["usermod", "-aG", "docker", username], check=False, capture=True)
        except KeyError:
            console.print(
                f"[yellow]![/yellow] User '{username}' not found; skipping docker group add."
            )
