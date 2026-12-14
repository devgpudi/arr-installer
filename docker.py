# Docker operations and compose generation
import logging
import re
import subprocess
import sys
from pathlib import Path

import questionary
import yaml
from rich.markup import escape

from config import SERVICE_DIRS
from models import InstallConfig
from ui import Panel, console


def create_folders(base_path: Path, selected_services: set[str]):
    dirs = [
        path for service, path in SERVICE_DIRS.items() if service in selected_services
    ]
    if selected_services.intersection(
        {"qbittorrent", "radarr", "sonarr", "jellyfin", "jellyseerr"}
    ):
        dirs.extend(["data/torrents", "data/media/movies", "data/media/tv"])

    for directory in dirs:
        (base_path / directory).mkdir(parents=True, exist_ok=True)
    logging.info("Folder structure generated/verified successfully.")
    console.print("[green]Folder structure checked[/green]")


def _port(config: InstallConfig, container_port: int, protocol: str = "tcp") -> str:
    host = f"{config.server_ip}:" if config.bind_ip else ""
    return f"{host}{container_port}:{container_port}/{protocol}"


def _linuxserver(
    image: str,
    container_name: str,
    config: InstallConfig,
    volumes: list[str],
    ports: list[str],
    extra_environment: dict[str, str] | None = None,
    healthcheck_port: int | None = None,
) -> dict:
    environment = {
        "PUID": str(config.puid),
        "PGID": str(config.pgid),
        "TZ": config.timezone,
    }
    if extra_environment:
        environment.update(extra_environment)

    service: dict = {
        "image": image,
        "container_name": container_name,
        "environment": environment,
        "volumes": volumes,
        "ports": ports,
        "restart": "unless-stopped",
    }
    if healthcheck_port is not None:
        service["healthcheck"] = {
            "test": [
                "CMD-SHELL",
                f"curl -fsS http://localhost:{healthcheck_port}/ >/dev/null || exit 1",
            ],
            "interval": "30s",
            "timeout": "5s",
            "retries": 5,
            "start_period": "60s",
        }
    return service


def _servarr(
    image: str,
    container_name: str,
    port: int,
    config: InstallConfig,
    extra_volumes: list[str] | None = None,
) -> dict:
    service = _linuxserver(
        image,
        container_name,
        config,
        [f"./config/{container_name}:/config", *(extra_volumes or [])],
        [_port(config, port)],
        healthcheck_port=port,
    )
    service["healthcheck"]["test"] = [
        "CMD-SHELL",
        f"curl -fsS http://localhost:{port}/ping >/dev/null || exit 1",
    ]
    return service


def build_compose(config: InstallConfig) -> dict:
    """Builds a Compose document using service names understood by the images."""
    selected = config.selected_services
    services: dict[str, dict] = {}

    if "qbittorrent" in selected:
        services["qbittorrent"] = _linuxserver(
            "lscr.io/linuxserver/qbittorrent:latest",
            "qbittorrent",
            config,
            ["./config/qbittorrent:/config", "./data/torrents:/data/torrents"],
            [
                _port(config, 8080),
                _port(config, 6881, "tcp"),
                _port(config, 6881, "udp"),
            ],
            {"WEBUI_PORT": "8080"},
            healthcheck_port=8080,
        )

    if "prowlarr" in selected:
        services["prowlarr"] = _servarr(
            "lscr.io/linuxserver/prowlarr:latest", "prowlarr", 9696, config
        )

    if "radarr" in selected:
        services["radarr"] = _servarr(
            "lscr.io/linuxserver/radarr:latest",
            "radarr",
            7878,
            config,
            ["./data:/data"],
        )

    if "sonarr" in selected:
        services["sonarr"] = _servarr(
            "lscr.io/linuxserver/sonarr:latest",
            "sonarr",
            8989,
            config,
            ["./data:/data"],
        )

    if "jellyfin" in selected:
        services["jellyfin"] = _linuxserver(
            "lscr.io/linuxserver/jellyfin:latest",
            "jellyfin",
            config,
            ["./config/jellyfin:/config", "./data/media:/data/media"],
            [_port(config, 8096)],
            healthcheck_port=8096,
        )
        services["jellyfin"]["healthcheck"]["test"] = [
            "CMD-SHELL",
            "curl -fsS http://localhost:8096/health >/dev/null || exit 1",
        ]

    if "jellyseerr" in selected:
        services["seerr"] = {
            "image": "ghcr.io/seerr-team/seerr:latest",
            "container_name": "seerr",
            "init": True,
            "environment": {"LOG_LEVEL": "info", "TZ": config.timezone},
            "volumes": ["./config/jellyseerr:/app/config"],
            "ports": [_port(config, 5055)],
            "restart": "unless-stopped",
            "security_opt": ["no-new-privileges:true"],
            "cap_drop": ["ALL"],
        }

    if "bazarr" in selected:
        services["bazarr"] = _linuxserver(
            "lscr.io/linuxserver/bazarr:latest",
            "bazarr",
            config,
            ["./config/bazarr:/config", "./data:/data"],
            [_port(config, 6767)],
            healthcheck_port=6767,
        )

    if "flaresolverr" in selected:
        services["flaresolverr"] = {
            "image": "flaresolverr/flaresolverr:latest",
            "container_name": "flaresolverr",
            "environment": {
                "LOG_LEVEL": "info",
                "LOG_HTML": "false",
                "CAPTCHA_SOLVER": "none",
                "TZ": config.timezone,
            },
            "ports": [_port(config, 8191)],
            "restart": "unless-stopped",
        }

    if "dashy" in selected:
        services["dashy"] = {
            "image": "lissy93/dashy:latest",
            "container_name": "dashy",
            "environment": {"TZ": config.timezone},
            "volumes": ["./config/dashy/conf.yml:/app/user-data/conf.yml"],
            "ports": [_port(config, 4000)],
            "restart": "unless-stopped",
        }

    return {"services": services}


def create_docker_compose(config: InstallConfig):
    compose_file = config.install_path / "docker-compose.yml"
    if compose_file.exists():
        backup = compose_file.with_name("docker-compose.yml.bak")
        backup.write_text(compose_file.read_text(encoding="utf-8"), encoding="utf-8")
        logging.info("Backed up existing docker-compose.yml to %s", backup)

    document = build_compose(config)
    compose_file.write_text(
        "# Generated by ARR Stack Installer\n"
        + yaml.safe_dump(
            document, sort_keys=False, default_flow_style=False, width=120
        ),
        encoding="utf-8",
    )
    logging.info("Created docker-compose.yml file successfully.")
    console.print("[green]Docker Compose file created[/green]")


def _run_compose(base_path: Path, args: list[str]) -> tuple[int, str]:
    command = ["docker", "compose", *args]
    logging.info("Running %s", " ".join(command))
    process = subprocess.Popen(
        command,
        cwd=base_path,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )

    output: list[str] = []
    assert process.stdout is not None
    for line in process.stdout:
        line = line.rstrip()
        if not line:
            continue
        output.append(line)
        logging.debug("compose: %s", line)
        console.print(f"[dim]{escape(line)}[/dim]")

    return process.wait(), "\n".join(output)


def _conflicting_container(output: str) -> str | None:
    match = re.search(
        r'container name "?/?([A-Za-z0-9_.-]+)"? is already in use',
        output,
        re.IGNORECASE,
    )
    return match.group(1) if match else None


def _conflicting_port(output: str) -> int | None:
    patterns = (
        r"Bind for .*?:(\d+) failed",
        r"port is already allocated",
        r"address already in use",
    )
    for pattern in patterns:
        match = re.search(pattern, output, re.IGNORECASE)
        if match:
            if match.lastindex:
                return int(match.group(1))
            return -1
    return None


def _containers_publishing_port(port: int) -> list[str]:
    try:
        result = subprocess.run(
            [
                "docker",
                "ps",
                "--filter",
                f"publish={port}",
                "--format",
                "{{.Names}}",
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        return [name for name in result.stdout.splitlines() if name]
    except Exception as exc:
        logging.debug("Could not list containers for port %s: %s", port, exc)
        return []


def _retry_after_conflict(base_path: Path, output: str) -> bool:
    container = _conflicting_container(output)
    if container:
        console.print(
            f"[bold red]Container name conflict:[/bold red] `{escape(container)}` already exists."
        )
        if questionary.confirm(
            f"Remove container `{container}` and retry? (Volumes are kept)",
            default=False,
        ).ask():
            subprocess.run(["docker", "rm", "-f", container], check=False)
            return True
        return False

    port = _conflicting_port(output)
    if port is not None:
        if port > 0:
            names = _containers_publishing_port(port)
            if names:
                console.print(
                    f"[bold red]Port {port} is already used by:[/bold red] {', '.join(names)}"
                )
                if questionary.confirm(
                    "Stop those containers and retry?", default=False
                ).ask():
                    subprocess.run(["docker", "stop", *names], check=False)
                    return True
                return False
        console.print(
            "[bold red]A published port is already in use.[/bold red] "
            "Stop the conflicting container or choose another server IP."
        )
        return False

    if "Conflict" in output or "already in use" in output:
        console.print(
            "[bold red]Docker reported an existing container conflict.[/bold red] "
            "Run `docker compose down` in the install folder and try again."
        )
        return False

    return False


def run_docker(base_path: Path):
    console.print(
        Panel.fit("[bold cyan]Launching Containers[/bold cyan]", border_style="cyan")
    )
    console.print("[yellow]Starting Docker containers...[/yellow]")

    validation = subprocess.run(
        ["docker", "compose", "config", "--quiet"],
        cwd=base_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if validation.returncode != 0:
        logging.error("Invalid docker-compose.yml: %s", validation.stderr)
        console.print(
            f"[bold red]Invalid docker-compose.yml:[/bold red] {escape(validation.stderr.strip())}"
        )
        sys.exit(1)

    code, output = _run_compose(base_path, ["up", "-d"])
    if code == 0:
        console.print("[green]Docker stack is running[/green]")
        return

    logging.error("Docker Compose up failed with exit code %s.", code)
    logging.error("Output:\n%s", output)

    if _retry_after_conflict(base_path, output):
        code, output = _run_compose(base_path, ["up", "-d"])
        if code == 0:
            console.print("[green]Docker stack is running[/green]")
            return
        logging.error("Docker Compose retry failed with exit code %s.", code)
        logging.error("Retry output:\n%s", output)

    console.print(
        "[bold red]Docker could not start the stack.[/bold red] "
        "Check `arr_installer.log` for the full output."
    )
    sys.exit(1)
