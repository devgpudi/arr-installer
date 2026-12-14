# User input collection and validation
import ipaddress
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo, available_timezones

import questionary
from rich.panel import Panel

from config import DEFAULT_INSTALL_PATH, SERVICE_CHOICES
from models import InstallConfig
from ui import console, render_setup_summary
from utils import get_lan_ip, get_puid_pgid, host_ip_addresses


def get_timezone_choices():
    choices = []
    try:
        now = datetime.now()
        for zone in available_timezones():
            try:
                z = ZoneInfo(zone)
                offset = now.astimezone(z).strftime("%z")
                pretty_offset = f"UTC{offset[:3]}:{offset[3:]}"
                display_name = f"({pretty_offset}) {zone}"
                choices.append((offset, display_name, zone))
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
            choices.append(("+0000", zone, zone))

    choices.sort(key=lambda item: item[2])
    choices.sort(key=lambda item: item[0])
    return [questionary.Choice(title=choice[1], value=choice[2]) for choice in choices]


def _validate_ipv4(value: str):
    try:
        ipaddress.IPv4Address(value.strip())
    except ValueError:
        return "Enter a valid IPv4 address, for example 192.168.1.10."
    return True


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


def prompt_install_path() -> Path:
    while True:
        raw = questionary.text(
            "Where do you want to install the server?", default=DEFAULT_INSTALL_PATH
        ).ask()
        if not raw or not raw.strip():
            console.print("[yellow]Please enter an install path.[/yellow]")
            continue

        path = Path(os.path.expandvars(raw.strip())).expanduser()
        try:
            path = path.resolve()
        except OSError:
            path = path.absolute()

        if path.exists() and not path.is_dir():
            console.print(f"[red]{path} exists and is not a directory.[/red]")
            continue

        try:
            path.mkdir(parents=True, exist_ok=True)
            probe = path / ".arr_installer_write_test"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
        except OSError as exc:
            console.print(f"[red]Cannot write to {path}: {exc}[/red]")
            continue

        return path


def prompt_confirmed_password():
    while True:
        password = questionary.password("Admin Password:").ask()
        if not password:
            console.print("[yellow]The password cannot be empty.[/yellow]")
            continue
        if len(password) < 8:
            console.print("[yellow]Use at least 8 characters.[/yellow]")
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
        if user and user.strip() and "\n" not in user:
            return user.strip()
        console.print("[yellow]Enter a username.[/yellow]")


def prompt_admin_email() -> str:
    email_pattern = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    while True:
        email = questionary.text(
            "Admin Email (used by Jellyseerr/Dashy):", default="admin@example.com"
        ).ask()
        if email and email_pattern.match(email):
            return email
        console.print("[yellow]Enter a valid email address.[/yellow]")


def get_user_input() -> InstallConfig:
    console.print(
        Panel.fit(
            "[bold cyan]ARR Stack Installer[/bold cyan]\n"
            "[dim]Docker-based media stack bootstrapper with API auto-linking[/dim]",
            border_style="bright_blue",
            padding=(1, 3),
        )
    )
    console.print("[dim]Detailed logs are being written to arr_installer.log[/dim]\n")

    install_path = prompt_install_path()

    tz_choices = get_timezone_choices()
    default_tz = next(
        (choice for choice in tz_choices if "Sao_Paulo" in choice.value),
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

    if "jellyseerr" in selected_services:
        selected_services.update({"jellyfin", "radarr", "sonarr"})
    if "flaresolverr" in selected_services:
        selected_services.add("prowlarr")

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
    )

    console.print("")
    console.print(render_setup_summary(config))

    if not questionary.confirm("Proceed with installation?", default=True).ask():
        console.print("[dim]Installation cancelled by user.[/dim]")
        sys.exit(0)

    return config
