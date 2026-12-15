# User input collection and validation
import ipaddress
import os
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo, available_timezones

import questionary
import yaml
from rich.panel import Panel

from config import (
    DEFAULT_INSTALL_PATH,
    SERVICE_CHOICES,
    SERVICES,
    normalize_services,
)
from models import InstallConfig
from ui import console, render_setup_summary
from utils import get_lan_ip, get_puid_pgid, host_ip_addresses

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
CONFIG_FILE_KEYS = {
    "install_path",
    "timezone",
    "services",
    "admin_user",
    "admin_pass",
    "admin_email",
    "server_ip",
    "bind_ip",
    "puid",
    "pgid",
    "weather_city",
    "weather_api_key",
}


def get_timezone_choices():
    choices = []
    try:
        now = datetime.now()
        for zone in available_timezones():
            try:
                z = ZoneInfo(zone)
                offset = now.astimezone(z).utcoffset() or timedelta(0)
                minutes = int(offset.total_seconds() // 60)
                sign = "+" if minutes >= 0 else "-"
                hours, mins = divmod(abs(minutes), 60)
                display_name = f"(UTC{sign}{hours:02d}:{mins:02d}) {zone}"
                choices.append((minutes, display_name, zone))
            except Exception:
                continue
    except Exception:
        pass

    if not choices:
        fallback_zones = [
            "America/Sao_Paulo",
            "America/New_York",
            "America/Los_Angeles",
            "Europe/London",
            "Europe/Paris",
            "Asia/Tokyo",
            "UTC",
        ]
        for zone in fallback_zones:
            choices.append((0, f"(UTC+00:00) {zone}", zone))

    choices.sort(key=lambda item: (item[0], item[2]))
    return [questionary.Choice(title=item[1], value=item[2]) for item in choices]


def detect_timezone() -> str | None:
    """Returns the host timezone when it can be detected reliably."""
    env_tz = os.environ.get("TZ")
    if env_tz and env_tz in available_timezones():
        return env_tz

    try:
        etc_timezone = Path("/etc/timezone").read_text(encoding="utf-8").strip()
        if etc_timezone in available_timezones():
            return etc_timezone
    except OSError:
        pass

    return None


def _validate_ipv4(value: str):
    try:
        ipaddress.IPv4Address(value.strip())
    except ValueError:
        return "Enter a valid IPv4 address, for example 192.168.1.10."
    return True


def parse_ipv4(value: str) -> str:
    try:
        return str(ipaddress.IPv4Address(value.strip()))
    except ValueError as exc:
        raise ValueError(f"Invalid IPv4 address: {value}") from exc


def validate_install_path(raw: str, create: bool = True) -> Path:
    if not raw or not raw.strip():
        raise ValueError("Please enter an install path.")

    path = Path(os.path.expandvars(raw.strip())).expanduser()
    try:
        path = path.resolve()
    except OSError:
        path = path.absolute()

    if path.exists() and not path.is_dir():
        raise ValueError(f"{path} exists and is not a directory.")

    if not create:
        return path

    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".arr_installer_write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
    except OSError as exc:
        raise ValueError(f"Cannot write to {path}: {exc}") from exc

    return path


def validate_username(value: str) -> str:
    if not value or not value.strip() or "\n" in value:
        raise ValueError("Enter a username.")
    return value.strip()


def validate_password(value: str) -> str:
    if not value:
        raise ValueError("The password cannot be empty.")
    if len(value) < 8:
        raise ValueError("Use at least 8 characters.")
    return value


def validate_email(value: str) -> str:
    if not value or not EMAIL_PATTERN.match(value):
        raise ValueError("Enter a valid email address.")
    return value


def prompt_server_ip() -> str:
    detected = get_lan_ip()
    console.print(
        Panel.fit(
            "[bold cyan]Server Address[/bold cyan]\n"
            "[dim]This IP is used in service links (Dashy, Jellyseerr and the final summary).[/dim]",
            border_style="cyan",
        )
    )
    while True:
        value = questionary.text(
            "Server IPv4 address:",
            default=detected,
            validate=_validate_ipv4,
        ).ask()
        if value:
            return value.strip()


def prompt_bind_ip(server_ip: str) -> bool:
    if server_ip not in host_ip_addresses():
        console.print(
            f"[yellow]The address {server_ip} is not assigned to this machine. "
            "Ports will stay published on all interfaces; the IP is used in links only.[/yellow]"
        )
        return False

    binding = questionary.confirm(
        f"Bind published ports only to {server_ip}? "
        "(Recommended on Linux; may fail on Docker Desktop)",
        default=False,
    ).ask()
    return bool(binding)


def prompt_install_path(create: bool = True) -> Path:
    while True:
        raw = questionary.text(
            "Where do you want to install the server?", default=DEFAULT_INSTALL_PATH
        ).ask()
        try:
            return validate_install_path(raw or "", create=create)
        except ValueError as exc:
            console.print(f"[red]{exc}[/red]")


def prompt_confirmed_password():
    while True:
        password = questionary.password("Admin Password:").ask()
        try:
            password = validate_password(password or "")
        except ValueError as exc:
            console.print(f"[yellow]{exc}[/yellow]")
            continue

        password_confirmation = questionary.password("Confirm Admin Password:").ask()
        if password == password_confirmation:
            return password

        console.print(
            Panel.fit(
                "[bold yellow]Passwords did not match.[/bold yellow]\n"
                "[dim]Please re-enter them to avoid locking yourself out later.[/dim]",
                border_style="yellow",
            )
        )


def prompt_admin_user() -> str:
    while True:
        user = questionary.text("Admin Username:").ask()
        try:
            return validate_username(user or "")
        except ValueError as exc:
            console.print(f"[yellow]{exc}[/yellow]")


def prompt_admin_email() -> str:
    while True:
        email = questionary.text(
            "Admin Email (used by Jellyseerr/Dashy):", default="admin@example.com"
        ).ask()
        try:
            return validate_email(email or "")
        except ValueError as exc:
            console.print(f"[yellow]{exc}[/yellow]")


def prompt_dashy_weather() -> tuple[str | None, str | None]:
    console.print(
        Panel.fit(
            "[bold cyan]Dashy Widgets[/bold cyan]\n"
            "[dim]The native weather widget uses a free OpenWeatherMap API key. "
            "Enter a city and key, or press Enter to skip.[/dim]",
            border_style="cyan",
        )
    )
    city = questionary.text(
        "Weather city (optional, press Enter to skip):"
    ).ask()
    if city is None or not city.strip():
        return None, None
    api_key = questionary.password(
        "OpenWeatherMap API key (press Enter to skip weather):"
    ).ask()
    if api_key is None or not api_key.strip():
        console.print(
            "[yellow]Weather widget skipped. Set weather_city and "
            "weather_api_key in the YAML config to enable it later.[/yellow]"
        )
        return None, None
    return city.strip(), api_key.strip()


def _parse_weather_settings(
    data: dict,
) -> tuple[str | None, str | None]:
    raw_city = data.get("weather_city")
    raw_key = data.get("weather_api_key")
    if raw_city is not None and not isinstance(raw_city, str):
        raise ValueError("weather_city must be a string.")
    if raw_key is not None and not isinstance(raw_key, str):
        raise ValueError("weather_api_key must be a string.")

    city = (raw_city or "").strip()
    api_key = (raw_key or "").strip()
    if not city and not api_key:
        return None, None
    if not city or not api_key:
        raise ValueError(
            "weather_city and weather_api_key must be provided together."
        )
    if "\n" in city or "\n" in api_key:
        raise ValueError(
            "weather_city and weather_api_key must be single-line values."
        )
    return city, api_key


def load_install_config(
    config_file: Path, create_path: bool = True
) -> InstallConfig:
    """Loads and validates a non-interactive YAML installation file."""
    try:
        raw = config_file.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"Could not read {config_file}: {exc}") from exc

    try:
        data = yaml.safe_load(raw)
    except yaml.YAMLError as exc:
        raise ValueError(f"Invalid YAML in {config_file}: {exc}") from exc

    if not isinstance(data, dict):
        raise ValueError("The config file must contain a YAML mapping.")

    unknown = sorted(str(key) for key in set(data) - CONFIG_FILE_KEYS)
    if unknown:
        raise ValueError(f"Unknown config keys: {', '.join(unknown)}")

    for required in ("install_path", "timezone", "services", "admin_user", "admin_pass"):
        if required not in data or data[required] in (None, "", []):
            raise ValueError(f"Missing required config key: {required}")

    raw_path = Path(
        os.path.expandvars(str(data["install_path"]))
    ).expanduser()
    if not raw_path.is_absolute():
        raw_path = config_file.resolve().parent / raw_path
    install_path = validate_install_path(str(raw_path), create=create_path)

    timezone = str(data["timezone"]).strip()
    try:
        ZoneInfo(timezone)
    except Exception as exc:
        raise ValueError(f"Invalid timezone: {timezone}") from exc

    services_data = data["services"]
    if not isinstance(services_data, list) or not services_data:
        raise ValueError("services must be a non-empty list.")

    selected: set[str] = set()
    for service in services_data:
        if not isinstance(service, str) or service not in SERVICES:
            raise ValueError(f"Unknown service: {service!r}")
        selected.add(service)
    selected = normalize_services(selected)

    admin_user = validate_username(str(data["admin_user"]))
    admin_pass = validate_password(str(data["admin_pass"]))
    admin_email = validate_email(str(data.get("admin_email") or "admin@example.com"))
    server_ip = parse_ipv4(str(data.get("server_ip") or get_lan_ip()))

    bind_ip = data.get("bind_ip", False)
    if not isinstance(bind_ip, bool):
        raise ValueError("bind_ip must be true or false.")
    if bind_ip and server_ip not in host_ip_addresses():
        raise ValueError(
            f"bind_ip is true, but {server_ip} is not assigned to this machine."
        )

    default_puid, default_pgid = get_puid_pgid()
    try:
        puid = int(data.get("puid", default_puid))
        pgid = int(data.get("pgid", default_pgid))
    except (TypeError, ValueError) as exc:
        raise ValueError("puid and pgid must be integers.") from exc
    if puid <= 0 or pgid <= 0:
        raise ValueError("puid and pgid must be positive integers.")

    weather_city, weather_api_key = _parse_weather_settings(data)

    return InstallConfig(
        install_path=install_path,
        timezone=timezone,
        selected_services=selected,
        admin_user=admin_user,
        admin_pass=admin_pass,
        admin_email=admin_email,
        server_ip=server_ip,
        bind_ip=bind_ip,
        puid=puid,
        pgid=pgid,
        weather_city=weather_city,
        weather_api_key=weather_api_key,
    )


def get_user_input(dry_run: bool = False) -> InstallConfig:
    console.print(
        Panel.fit(
            "[bold cyan]ARR Stack Installer[/bold cyan]\n"
            "[dim]Docker-based media stack bootstrapper with API auto-linking[/dim]",
            border_style="bright_blue",
            padding=(1, 3),
        )
    )
    console.print("[dim]Detailed logs are being written to arr_installer.log[/dim]\n")

    install_path = prompt_install_path(create=not dry_run)

    tz_choices = get_timezone_choices()
    local_tz = detect_timezone()
    default_tz = next(
        (choice for choice in tz_choices if choice.value == local_tz),
        None,
    )
    if default_tz is None:
        default_tz = next(
            (choice for choice in tz_choices if "Sao_Paulo" in str(choice.value)),
            tz_choices[0],
        )
    timezone = questionary.select(
        "Select your Timezone:",
        choices=tz_choices,
        default=default_tz,
        use_indicator=True,
    ).ask()

    server_ip = prompt_server_ip()
    bind_ip = prompt_bind_ip(server_ip)

    service_choices = [
        questionary.Choice(
            service["name"], checked=service["checked"], value=service["value"]
        )
        for service in SERVICE_CHOICES
    ]
    selected_services = set(
        questionary.checkbox(
            "Select the services to install:",
            choices=service_choices,
            validate=lambda value: True if value else "Select at least one service.",
        ).ask()
        or []
    )
    selected_services = normalize_services(selected_services)

    weather_city, weather_api_key = None, None
    if "dashy" in selected_services:
        weather_city, weather_api_key = prompt_dashy_weather()

    console.print(
        Panel.fit(
            "[bold cyan]Global Credentials[/bold cyan]\n"
            "[dim]Applied to Jellyfin, Sonarr, Radarr, Prowlarr and qBittorrent[/dim]",
            border_style="cyan",
        )
    )
    admin_user = prompt_admin_user()
    admin_pass = prompt_confirmed_password()
    admin_email = prompt_admin_email()
    puid, pgid = get_puid_pgid()

    config = InstallConfig(
        install_path=install_path,
        timezone=timezone,
        selected_services=selected_services,
        admin_user=admin_user,
        admin_pass=admin_pass,
        admin_email=admin_email,
        server_ip=server_ip,
        bind_ip=bind_ip,
        puid=puid,
        pgid=pgid,
        weather_city=weather_city,
        weather_api_key=weather_api_key,
    )

    console.print("")
    console.print(render_setup_summary(config))

    if not questionary.confirm("Proceed with installation?", default=True).ask():
        console.print("[dim]Installation cancelled by user.[/dim]")
        sys.exit(0)

    return config
