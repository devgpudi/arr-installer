# Typed installation settings shared between the CLI, Compose generator and services.
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class InstallConfig:
    install_path: Path
    timezone: str
    selected_services: set[str]
    admin_user: str
    admin_pass: str
    admin_email: str
    server_ip: str
    bind_ip: bool
    puid: int
    pgid: int
    weather_city: str | None = None
    weather_api_key: str | None = None
