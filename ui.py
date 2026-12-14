# User interface functions using Rich
from rich.console import Console
from rich.panel import Panel
from rich.spinner import Spinner
from rich.table import Table
from rich.text import Text

from models import InstallConfig
from status import Status

console = Console()


def make_status(state: str, label: str, style: str | None = None):
    return {"state": state, "label": label, "style": style}


def pending(label: str):
    return make_status(Status.PENDING, label)


def progress(label: str):
    return make_status(Status.IN_PROGRESS, label)


def success(label: str):
    return make_status(Status.SUCCESS, label)


def failure(label: str):
    return make_status(Status.ERROR, label)


def warning(label: str):
    return make_status(Status.WARNING, label)


def info(label: str):
    return make_status(Status.INFO, label)


def render_status(cell):
    if not isinstance(cell, dict):
        return cell

    state = cell["state"]
    label = cell["label"]
    style = cell.get("style")

    if state == Status.IN_PROGRESS:
        return Spinner(
            "dots", text=Text(label, style=style or "bold cyan"), style=style or "cyan"
        )
    if state == Status.SUCCESS:
        return Text(label, style=style or "bold green")
    if state == Status.ERROR:
        return Text(label, style=style or "bold red")
    if state == Status.WARNING:
        return Text(label, style=style or "bold yellow")
    if state == Status.INFO:
        return Text(label, style=style or "bold blue")
    return Text(label, style=style or "dim")


def render_setup_summary(config: InstallConfig):
    service_list = ", ".join(
        sorted(service.title() for service in config.selected_services)
    )
    summary = Table.grid(padding=(0, 2))
    summary.add_column(style="bold cyan", justify="right")
    summary.add_column(style="white")
    summary.add_row("Install Path", str(config.install_path))
    summary.add_row("Timezone", config.timezone)
    summary.add_row("Server IP", config.server_ip)
    summary.add_row(
        "Port binding",
        f"Only {config.server_ip}" if config.bind_ip else "All interfaces",
    )
    summary.add_row("Admin User", config.admin_user)
    summary.add_row("Admin Email", config.admin_email)
    summary.add_row("PUID / PGID", f"{config.puid} / {config.pgid}")
    summary.add_row("Services", service_list)
    return Panel(
        summary,
        title="Configuration Summary",
        border_style="bright_blue",
        padding=(1, 2),
    )


def _service_url(config: InstallConfig, port: int) -> str:
    return f"http://{config.server_ip}:{port}"


def render_next_steps_panel(config: InstallConfig):
    services = config.selected_services
    lines = []
    if "dashy" in services:
        lines.append(f"[bold cyan]Dashboard[/bold cyan]  {_service_url(config, 4000)}")
    if "prowlarr" in services:
        lines.append(f"[bold cyan]Prowlarr[/bold cyan]  {_service_url(config, 9696)}")
    if "radarr" in services:
        lines.append(f"[bold cyan]Radarr[/bold cyan]  {_service_url(config, 7878)}")
    if "sonarr" in services:
        lines.append(f"[bold cyan]Sonarr[/bold cyan]  {_service_url(config, 8989)}")
    if "jellyfin" in services:
        lines.append(f"[bold cyan]Jellyfin[/bold cyan]  {_service_url(config, 8096)}")
    if "jellyseerr" in services:
        lines.append(f"[bold cyan]Jellyseerr[/bold cyan]  {_service_url(config, 5055)}")
    if "bazarr" in services:
        lines.append(f"[bold cyan]Bazarr[/bold cyan]  {_service_url(config, 6767)}")
    if "qbittorrent" in services:
        lines.append(
            f"[bold cyan]qBittorrent[/bold cyan]  {_service_url(config, 8080)}"
        )
    if "flaresolverr" in services:
        lines.append(
            f"[bold cyan]FlareSolverr[/bold cyan]  {_service_url(config, 8191)}"
        )

    if "prowlarr" in services:
        lines.extend(
            [
                "",
                "[bold yellow]Manual step:[/bold yellow] Add your indexers in Prowlarr.",
            ]
        )
    if "bazarr" in services:
        lines.append(
            "[bold yellow]Manual step:[/bold yellow] Configure subtitle providers in Bazarr."
        )
    if "qbittorrent" in services:
        lines.append(
            f"[dim]qBittorrent uses the admin credentials for {config.admin_user}.[/dim]"
        )

    return Panel(
        "\n".join(lines),
        title="Ready",
        subtitle="Open the services you need",
        border_style="green",
        padding=(1, 2),
    )
