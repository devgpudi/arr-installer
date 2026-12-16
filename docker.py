# Docker operations and compose generation
import logging
import re
import socket
import subprocess
from pathlib import Path

import questionary
import yaml
from rich.markup import escape

from config import DASHY_WEATHER_ENV, SERVICE_DIRS, SERVICES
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


def _port(
    config: InstallConfig,
    published_port: int,
    container_port: int | None = None,
    protocol: str = "tcp",
) -> str:
    host = f"{config.server_ip}:" if config.bind_ip else ""
    internal_port = container_port or published_port
    return f"{host}{published_port}:{internal_port}/{protocol}"


def _healthcheck(
    port: int, path: str, allow_auth: bool
) -> dict:
    if allow_auth:
        test = (
            f"curl -s -o /dev/null -w '%{{http_code}}' "
            f"http://localhost:{port}{path} | grep -qE '^(200|401|403)$' || exit 1"
        )
    else:
        test = f"curl -fsS http://localhost:{port}{path} >/dev/null || exit 1"

    return {
        "test": ["CMD-SHELL", test],
        "interval": "30s",
        "timeout": "5s",
        "retries": 5,
        "start_period": "60s",
    }


def _service_volume(key: str, container_path: str) -> str:
    return f"./{SERVICE_DIRS[key]}:{container_path}"


def _linuxserver(
    image: str,
    container_name: str,
    config: InstallConfig,
    volumes: list[str],
    ports: list[str],
    extra_environment: dict[str, str] | None = None,
    healthcheck_port: int | None = None,
    healthcheck_path: str = "/",
    healthcheck_auth: bool = False,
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
        service["healthcheck"] = _healthcheck(
            healthcheck_port, healthcheck_path, healthcheck_auth
        )
    return service


def _servarr(
    key: str,
    config: InstallConfig,
    extra_volumes: list[str] | None = None,
) -> dict:
    spec = SERVICES[key]
    return _linuxserver(
        spec.image,
        spec.container_name,
        config,
        [f"./{SERVICE_DIRS[key]}:/config", *(extra_volumes or [])],
        [_port(config, spec.port, spec.internal_port)],
        healthcheck_port=spec.internal_port,
        healthcheck_path=spec.healthcheck_path,
        healthcheck_auth=spec.healthcheck_auth,
    )


def build_compose(config: InstallConfig) -> dict:
    """Builds a Compose document using service names understood by the images."""
    selected = config.selected_services
    services: dict[str, dict] = {}

    if "qbittorrent" in selected:
        spec = SERVICES["qbittorrent"]
        published_ports = [_port(config, spec.port, spec.internal_port)]
        for extra_port in spec.extra_ports:
            published_ports.extend(
                [
                    _port(config, extra_port, protocol="tcp"),
                    _port(config, extra_port, protocol="udp"),
                ]
            )
        services["qbittorrent"] = _linuxserver(
            spec.image,
            spec.container_name,
            config,
            [
                _service_volume("qbittorrent", "/config"),
                "./data/torrents:/data/torrents",
            ],
            published_ports,
            {
                "WEBUI_PORT": str(spec.internal_port),
                "TORRENTING_PORT": str(spec.extra_ports[0]),
            },
            healthcheck_port=spec.internal_port,
            healthcheck_path=spec.healthcheck_path,
            healthcheck_auth=spec.healthcheck_auth,
        )

    if "prowlarr" in selected:
        services["prowlarr"] = _servarr("prowlarr", config)

    if "jackett" in selected:
        spec = SERVICES["jackett"]
        # Jackett only needs /config; /downloads is an optional blackhole.
        services["jackett"] = _linuxserver(
            spec.image,
            spec.container_name,
            config,
            [_service_volume("jackett", "/config")],
            [_port(config, spec.port, spec.internal_port)],
            extra_environment={"AUTO_UPDATE": "false"},
            healthcheck_port=spec.internal_port,
            healthcheck_path=spec.healthcheck_path,
            healthcheck_auth=spec.healthcheck_auth,
        )

    if "radarr" in selected:
        services["radarr"] = _servarr("radarr", config, ["./data:/data"])

    if "sonarr" in selected:
        services["sonarr"] = _servarr("sonarr", config, ["./data:/data"])

    if "jellyfin" in selected:
        spec = SERVICES["jellyfin"]
        services["jellyfin"] = _linuxserver(
            spec.image,
            spec.container_name,
            config,
            [
                _service_volume("jellyfin", "/config"),
                "./data/media:/data/media",
            ],
            [_port(config, spec.port, spec.internal_port)],
            healthcheck_port=spec.internal_port,
            healthcheck_path=spec.healthcheck_path,
        )

    if "jellyseerr" in selected:
        spec = SERVICES["jellyseerr"]
        services[spec.container_name] = {
            "image": spec.image,
            "container_name": spec.container_name,
            "init": True,
            "environment": {"LOG_LEVEL": "info", "TZ": config.timezone},
            "volumes": [_service_volume("jellyseerr", "/app/config")],
            "ports": [_port(config, spec.port, spec.internal_port)],
            "restart": "unless-stopped",
            "security_opt": ["no-new-privileges:true"],
            "cap_drop": ["ALL"],
        }

    if "bazarr" in selected:
        spec = SERVICES["bazarr"]
        services["bazarr"] = _linuxserver(
            spec.image,
            spec.container_name,
            config,
            [
                _service_volume("bazarr", "/config"),
                "./data:/data",
            ],
            [_port(config, spec.port, spec.internal_port)],
            healthcheck_port=spec.internal_port,
            healthcheck_path=spec.healthcheck_path,
        )

    if "flaresolverr" in selected:
        spec = SERVICES["flaresolverr"]
        services["flaresolverr"] = {
            "image": spec.image,
            "container_name": spec.container_name,
            "environment": {
                "LOG_LEVEL": "info",
                "LOG_HTML": "false",
                "CAPTCHA_SOLVER": "none",
                "TZ": config.timezone,
            },
            "ports": [_port(config, spec.port, spec.internal_port)],
            "restart": "unless-stopped",
        }

    if "ntfy" in selected or "diun" in selected:
        ntfy_spec = SERVICES["ntfy"]
        services["ntfy"] = {
            "image": ntfy_spec.image,
            "container_name": ntfy_spec.container_name,
            "command": ["serve"],
            "environment": {
                "TZ": config.timezone,
                "NTFY_BASE_URL": f"http://{config.server_ip}:{ntfy_spec.port}",
                "NTFY_CACHE_FILE": "/var/cache/ntfy/cache.db",
                "NTFY_WEB_ROOT": "/",
            },
            "volumes": [_service_volume("ntfy", "/var/cache/ntfy")],
            "ports": [_port(config, ntfy_spec.port, ntfy_spec.internal_port)],
            "restart": "unless-stopped",
            "healthcheck": {
                "test": [
                    "CMD-SHELL",
                    "wget -q -O /dev/null http://localhost:80/v1/health || exit 1",
                ],
                "interval": "30s",
                "timeout": "5s",
                "retries": 5,
                "start_period": "30s",
            },
        }

        diun_spec = SERVICES["diun"]
        services["diun"] = {
            "image": diun_spec.image,
            "container_name": diun_spec.container_name,
            "command": ["serve", "--config", "/etc/diun/diun.yml"],
            "environment": {"TZ": config.timezone},
            "volumes": [
                _service_volume("diun", "/data"),
                f"./{SERVICE_DIRS['diun']}/diun.yml:/etc/diun/diun.yml:ro",
                f"./{SERVICE_DIRS['diun']}/images.yml:/etc/diun/images.yml:ro",
            ],
            "restart": "unless-stopped",
            "depends_on": ["ntfy"],
            "healthcheck": {
                "test": ["CMD", "diun", "healthcheck"],
                "interval": "30s",
                "timeout": "5s",
                "retries": 5,
                "start_period": "60s",
            },
        }

    if "dashy" in selected:
        spec = SERVICES["dashy"]
        dashy_environment = {
            "TZ": config.timezone,
            "PORT": str(spec.internal_port),
        }
        if config.weather_city and config.weather_api_key:
            dashy_environment[DASHY_WEATHER_ENV] = config.weather_api_key
        services["dashy"] = {
            "image": spec.image,
            "container_name": spec.container_name,
            "environment": dashy_environment,
            "volumes": [
                f"./{SERVICE_DIRS['dashy']}/conf.yml:/app/user-data/conf.yml"
            ],
            "ports": [_port(config, spec.port, spec.internal_port)],
            "restart": "unless-stopped",
        }

    return {"services": services}


def render_compose(config: InstallConfig) -> str:
    """Returns the Compose YAML without writing anything to disk."""
    return "# Generated by ARR Stack Installer\n" + yaml.safe_dump(
        build_compose(config),
        sort_keys=False,
        default_flow_style=False,
        width=120,
    )


def create_docker_compose(config: InstallConfig):
    compose_file = config.install_path / "docker-compose.yml"
    if compose_file.exists():
        backup = compose_file.with_name("docker-compose.yml.bak")
        backup.write_text(compose_file.read_text(encoding="utf-8"), encoding="utf-8")
        logging.info("Backed up existing docker-compose.yml to %s", backup)

    compose_file.write_text(render_compose(config), encoding="utf-8")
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
            timeout=15,
        )
        return [name for name in result.stdout.splitlines() if name]
    except Exception as exc:
        logging.debug("Could not list containers for port %s: %s", port, exc)
        return []


def _port_is_free(host: str, port: int) -> bool:
    """Checks whether a host port can be bound by a new process."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((host, port))
        return True
    except OSError:
        return False


def find_port_conflicts(config: InstallConfig) -> dict[int, list[str]]:
    """Lists selected service ports used by containers that are not ours."""
    expected = {
        SERVICES[key].container_name for key in config.selected_services
    }
    host = config.server_ip if config.bind_ip else "0.0.0.0"
    conflicts: dict[int, list[str]] = {}

    for key in sorted(config.selected_services):
        spec = SERVICES[key]
        if spec.port <= 0:
            continue
        for port in (spec.port, *spec.extra_ports):
            names = _containers_publishing_port(port)
            foreign = [name for name in names if name not in expected]
            if foreign:
                conflicts[port] = foreign
            elif not names and not _port_is_free(host, port):
                conflicts[port] = []

    return conflicts


def check_port_conflicts(config: InstallConfig, interactive: bool = True) -> bool:
    """Returns True when it is safe to start, asking before ignoring conflicts."""
    conflicts = find_port_conflicts(config)
    if not conflicts:
        return True

    lines = []
    for port, names in sorted(conflicts.items()):
        owners = ", ".join(names) if names else "another process"
        lines.append(f"Port {port} is already in use by: {owners}")

    console.print(
        Panel(
            "\n".join(lines),
            title="Port conflicts",
            border_style="red",
        )
    )
    if not interactive:
        console.print(
            "[bold red]Non-interactive mode: resolve the port conflicts "
            "and run again.[/bold red]"
        )
        return False

    return bool(
        questionary.confirm(
            "Some ports are already in use. Continue anyway?",
            default=False,
        ).ask()
    )


def _retry_after_conflict(
    base_path: Path, output: str, interactive: bool = True
) -> bool:
    container = _conflicting_container(output)
    if container:
        console.print(
            f"[bold red]Container name conflict:[/bold red] "
            f"`{escape(container)}` already exists."
        )
        if not interactive:
            return False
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
                    f"[bold red]Port {port} is already used by:[/bold red] "
                    f"{', '.join(names)}"
                )
                if not interactive:
                    return False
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


def run_docker(base_path: Path, interactive: bool = True):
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
        timeout=60,
    )
    if validation.returncode != 0:
        logging.error("Invalid docker-compose.yml: %s", validation.stderr)
        raise RuntimeError(
            f"Invalid docker-compose.yml: {validation.stderr.strip()}"
        )

    code, output = _run_compose(base_path, ["up", "-d"])
    if code == 0:
        console.print("[green]Docker stack is running[/green]")
        return

    logging.error("Docker Compose up failed with exit code %s.", code)
    logging.error("Output:\n%s", output)

    if _retry_after_conflict(base_path, output, interactive):
        code, output = _run_compose(base_path, ["up", "-d"])
        if code == 0:
            console.print("[green]Docker stack is running[/green]")
            return
        logging.error("Docker Compose retry failed with exit code %s.", code)
        logging.error("Retry output:\n%s", output)

    raise RuntimeError(
        "Docker could not start the stack. Check `arr_installer.log` for details."
    )
