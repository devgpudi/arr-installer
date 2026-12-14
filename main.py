#!/usr/bin/env python3
"""
ARR Stack Installer - Docker-based media stack bootstrapper with API auto-linking
"""

import argparse
import concurrent.futures
import logging
import os
import subprocess
import sys
import threading
import time
from logging.handlers import RotatingFileHandler

import questionary
import requests
from rich.live import Live
from rich.panel import Panel

from api import (
    configure_download_client,
    configure_prowlarr_app,
    configure_prowlarr_flaresolverr,
)
from config import service_url, set_api_host
from docker import create_docker_compose, create_folders, run_docker
from input import get_user_input
from services.arr_services import boot_and_auth_servarr
from services.bazarr import boot_and_auth_bazarr, configure_bazarr
from services.dashy import pre_configure_dashy
from services.jellyfin import boot_and_auth_jellyfin
from services.jellyseerr import boot_jellyseerr_bootstrap, configure_jellyseerr
from services.qbittorrent import pre_configure_qbittorrent
from status import Status
from ui import (
    console,
    render_next_steps_panel,
    render_status,
)
from ui import info as status_info
from ui import pending as status_pending
from ui import success as status_success


def setup_logging(verbose: bool = False, debug: bool = False):
    level = logging.DEBUG if verbose or debug else logging.INFO
    handler = RotatingFileHandler(
        "arr_installer.log",
        maxBytes=5_000_000,
        backupCount=3,
        encoding="utf-8",
    )
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=[handler],
        force=True,
    )
    logging.getLogger("urllib3").setLevel(logging.WARNING)


def check_prerequisites():
    """Check if Docker is available before proceeding."""
    console.print("[yellow]Checking Docker availability...[/yellow]")

    try:
        result = subprocess.run(
            ["docker", "--version"], capture_output=True, text=True, check=True
        )
        console.print(f"[green]Docker available: {result.stdout.strip()}[/green]")
    except (subprocess.CalledProcessError, FileNotFoundError):
        console.print(
            "[bold red]Error: Docker is not installed or not available in PATH.[/bold red]"
        )
        console.print(
            "[dim]Please install Docker and ensure it's running before proceeding.[/dim]"
        )
        sys.exit(1)

    try:
        result = subprocess.run(
            ["docker", "compose", "version"], capture_output=True, text=True, check=True
        )
        console.print(
            f"[green]Docker Compose available: {result.stdout.strip()}[/green]"
        )
    except (subprocess.CalledProcessError, FileNotFoundError):
        console.print("[bold red]Error: Docker Compose is not available.[/bold red]")
        console.print("[dim]Please ensure Docker Compose is installed.[/dim]")
        sys.exit(1)


def _confirm_compose_overwrite(install_path):
    compose_path = install_path / "docker-compose.yml"
    if not compose_path.exists():
        return

    console.print(
        f"[yellow]Warning: A docker-compose.yml file already exists at {compose_path}[/yellow]"
    )
    if not questionary.confirm(
        "Overwrite it? A .bak copy will be kept.",
        default=False,
    ).ask():
        console.print("[dim]Installation cancelled by user.[/dim]")
        sys.exit(0)


def _preconfigure_dashy(config):
    if "dashy" not in config.selected_services:
        return

    dashy_config = config.install_path / "config/dashy/conf.yml"
    if (
        dashy_config.exists()
        and not questionary.confirm(
            "Dashy configuration already exists. Regenerate it?",
            default=False,
        ).ask()
    ):
        console.print("[dim]Keeping the existing Dashy configuration.[/dim]")
        return

    pre_configure_dashy(config.install_path, config.selected_services, config.server_ip)


def _warn_windows_sqlite():
    if os.name != "nt":
        return
    console.print(
        Panel.fit(
            "[bold yellow]Windows / Docker Desktop notice[/bold yellow]\n"
            "[dim]Stateful Linux containers keep SQLite databases on bind mounts. "
            "Stop the stack before backups and avoid editing files while it runs. "
            "For heavy use, prefer a WSL2 path or named volumes.[/dim]",
            border_style="yellow",
        )
    )


def main(verbose=False, debug=False):
    setup_logging(verbose=verbose, debug=debug)
    logging.info("--- Starting Installer Script Session ---")

    check_prerequisites()
    config = get_user_input()
    set_api_host(config.server_ip if config.bind_ip else "localhost")

    install_path = config.install_path
    selected_services = config.selected_services
    include_fs = "flaresolverr" in selected_services
    include_dashy = "dashy" in selected_services
    configure_js = "jellyseerr" in selected_services
    include_qbit = "qbittorrent" in selected_services

    _confirm_compose_overwrite(install_path)
    _warn_windows_sqlite()

    create_folders(install_path, selected_services)
    if include_qbit:
        pre_configure_qbittorrent(install_path, config.admin_user, config.admin_pass)
    _preconfigure_dashy(config)

    create_docker_compose(config)
    run_docker(install_path)

    console.print("")
    console.print(
        Panel.fit(
            "[bold cyan]Booting Services[/bold cyan]\n"
            "[dim]Waiting for containers and APIs to come online...[/dim]",
            border_style="bright_blue",
        )
    )

    status_data = {}
    if "prowlarr" in selected_services:
        status_data["Prowlarr"] = {
            "url": f"http://{config.server_ip}:9696",
            "api": status_pending("Pending"),
            "auth": status_pending("Pending"),
            "link": status_pending("Pending"),
        }
    if "sonarr" in selected_services:
        status_data["Sonarr"] = {
            "url": f"http://{config.server_ip}:8989",
            "api": status_pending("Pending"),
            "auth": status_pending("Pending"),
            "link": status_pending("Pending"),
        }
    if "radarr" in selected_services:
        status_data["Radarr"] = {
            "url": f"http://{config.server_ip}:7878",
            "api": status_pending("Pending"),
            "auth": status_pending("Pending"),
            "link": status_pending("Pending"),
        }
    if "jellyfin" in selected_services:
        status_data["Jellyfin"] = {
            "url": f"http://{config.server_ip}:8096",
            "api": status_pending("Pending"),
            "auth": status_pending("Pending"),
            "link": status_info("N/A"),
        }
    if configure_js:
        status_data["Jellyseerr"] = {
            "url": f"http://{config.server_ip}:5055",
            "api": status_pending("Pending"),
            "auth": status_info("Uses Jellyfin"),
            "link": status_pending("Pending"),
        }
    if "bazarr" in selected_services:
        status_data["Bazarr"] = {
            "url": f"http://{config.server_ip}:6767",
            "api": status_pending("Pending"),
            "auth": status_pending("Pending"),
            "link": status_pending("Pending"),
        }
    if include_fs:
        status_data["FlareSolverr"] = {
            "url": f"http://{config.server_ip}:8191",
            "api": status_info("Waiting for API"),
            "auth": status_info("N/A"),
            "link": status_pending("Pending"),
        }
    if include_qbit:
        status_data["qBittorrent"] = {
            "url": f"http://{config.server_ip}:8080",
            "api": status_pending("Pending"),
            "auth": status_info("Admin login"),
            "link": status_info("N/A"),
        }
    if include_dashy:
        status_data["Dashy"] = {
            "url": f"http://{config.server_ip}:4000",
            "api": status_success("Configured"),
            "auth": status_info("N/A"),
            "link": status_info("Dashboard ready"),
        }

    def generate_table():
        from rich.table import Table, box

        table = Table(
            title=f"Setup Progress  {config.timezone}",
            title_style="bold bright_blue",
            box=box.ROUNDED,
            header_style="bold white",
            row_styles=["none", "dim"],
            pad_edge=False,
        )
        table.add_column("Application", style="bold cyan", min_width=12)
        table.add_column("Service URL", style="magenta", min_width=22)
        table.add_column("API / Boot", style="white", min_width=18)
        table.add_column("Auth Config", style="white", min_width=18)
        table.add_column("App Linking", style="white", min_width=18)
        for app, data in status_data.items():
            table.add_row(
                app,
                data["url"],
                render_status(data["api"]),
                render_status(data["auth"]),
                render_status(data["link"]),
            )
        return table

    keys = {}
    jellyfin_ready = False
    status_lock = threading.Lock()

    with Live(generate_table(), refresh_per_second=4) as live:

        def update_status(app, col, state, label):
            with status_lock:
                status_data[app][col] = {"state": state, "label": label}
                live.update(generate_table())

        logging.info("Starting Phase 1: Boot and Initialization Threading...")
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as executor:
            futures = {}
            if "prowlarr" in selected_services:
                futures["prowlarr"] = executor.submit(
                    boot_and_auth_servarr,
                    "prowlarr",
                    "Prowlarr",
                    9696,
                    "v1",
                    keys,
                    config.admin_user,
                    config.admin_pass,
                    update_status,
                )
            if "sonarr" in selected_services:
                futures["sonarr"] = executor.submit(
                    boot_and_auth_servarr,
                    "sonarr",
                    "Sonarr",
                    8989,
                    "v3",
                    keys,
                    config.admin_user,
                    config.admin_pass,
                    update_status,
                )
            if "radarr" in selected_services:
                futures["radarr"] = executor.submit(
                    boot_and_auth_servarr,
                    "radarr",
                    "Radarr",
                    7878,
                    "v3",
                    keys,
                    config.admin_user,
                    config.admin_pass,
                    update_status,
                )
            if "jellyfin" in selected_services:
                futures["jellyfin"] = executor.submit(
                    boot_and_auth_jellyfin,
                    config.admin_user,
                    config.admin_pass,
                    update_status,
                )
            if configure_js:
                futures["jellyseerr"] = executor.submit(
                    boot_jellyseerr_bootstrap, keys, update_status
                )
            if "bazarr" in selected_services:
                futures["bazarr"] = executor.submit(
                    boot_and_auth_bazarr, keys, update_status
                )
            if include_fs:

                def check_fs():
                    update_status(
                        "FlareSolverr", "api", Status.IN_PROGRESS, "Waiting for API"
                    )
                    for _ in range(30):
                        try:
                            if (
                                requests.get(
                                    service_url(8191, "/"), timeout=2
                                ).status_code
                                == 200
                            ):
                                update_status(
                                    "FlareSolverr", "api", Status.SUCCESS, "Online"
                                )
                                return
                        except Exception:
                            pass
                        time.sleep(2)
                    update_status("FlareSolverr", "api", Status.ERROR, "Boot failed")

                futures["flaresolverr"] = executor.submit(check_fs)

            if include_qbit:

                def check_qbit():
                    update_status(
                        "qBittorrent", "api", Status.IN_PROGRESS, "Waiting for WebUI"
                    )
                    for _ in range(45):
                        try:
                            code = requests.get(
                                service_url(8080, "/"), timeout=2
                            ).status_code
                            if code in (200, 401, 403):
                                update_status(
                                    "qBittorrent", "api", Status.SUCCESS, "WebUI online"
                                )
                                return
                        except Exception:
                            pass
                        time.sleep(2)
                    update_status("qBittorrent", "api", Status.ERROR, "Boot failed")

                futures["qbittorrent"] = executor.submit(check_qbit)

            for name, future in futures.items():
                result = future.result()
                if name == "jellyfin":
                    jellyfin_ready = result

        console.print("")
        console.print(
            Panel.fit(
                "[bold yellow]Linking Services[/bold yellow]\n"
                "[dim]Configuring inter-app connections...[/dim]",
                border_style="yellow",
            )
        )
        logging.info("Starting Phase 2: Inter-App Linking...")
        qbit_results: dict[str, tuple[bool, str]] = {}
        if include_qbit:
            for app_id, app_port, app_version in (
                ("sonarr", 8989, "v3"),
                ("radarr", 7878, "v3"),
                ("prowlarr", 9696, "v1"),
            ):
                if app_id not in keys:
                    continue
                qbit_results[app_id] = configure_download_client(
                    app_id,
                    keys[app_id],
                    app_port,
                    app_version,
                    config.admin_user,
                    config.admin_pass,
                )

        def qbit_label(app_id: str) -> str:
            result = qbit_results.get(app_id)
            if result is None:
                return ""
            dc_ok, dc_msg = result
            return (
                " | qBittorrent ready" if dc_ok else f" | qBittorrent failed ({dc_msg})"
            )

        linked_via_prowlarr: set[str] = set()
        if "prowlarr" in keys:
            update_status("Prowlarr", "link", Status.IN_PROGRESS, "Linking services")
            linked_all = True

            if "sonarr" in keys:
                ok, message = configure_prowlarr_app(
                    keys["prowlarr"], "sonarr", keys["sonarr"], 8989
                )
                linked_all &= ok
                linked_via_prowlarr.add("sonarr")
                status_str = ("Linked" if ok else f"Failed ({message})") + qbit_label(
                    "sonarr"
                )
                update_status(
                    "Sonarr",
                    "link",
                    Status.SUCCESS if ok else Status.ERROR,
                    status_str,
                )

            if "radarr" in keys:
                ok, message = configure_prowlarr_app(
                    keys["prowlarr"], "radarr", keys["radarr"], 7878
                )
                linked_all &= ok
                linked_via_prowlarr.add("radarr")
                status_str = ("Linked" if ok else f"Failed ({message})") + qbit_label(
                    "radarr"
                )
                update_status(
                    "Radarr",
                    "link",
                    Status.SUCCESS if ok else Status.ERROR,
                    status_str,
                )

            if include_fs:
                ok, message = configure_prowlarr_flaresolverr(keys["prowlarr"])
                linked_all &= ok
                update_status(
                    "FlareSolverr",
                    "link",
                    Status.SUCCESS if ok else Status.ERROR,
                    "Linked to Prowlarr" if ok else f"Failed ({message})",
                )

            if linked_all:
                update_status(
                    "Prowlarr",
                    "link",
                    Status.SUCCESS,
                    "Linked" + qbit_label("prowlarr"),
                )
            else:
                update_status(
                    "Prowlarr",
                    "link",
                    Status.WARNING,
                    "Partial or failed" + qbit_label("prowlarr"),
                )

        for app_id, display_name in (("sonarr", "Sonarr"), ("radarr", "Radarr")):
            if app_id in keys and app_id not in linked_via_prowlarr:
                result = qbit_results.get(app_id)
                if result is None:
                    continue
                dc_ok, dc_msg = result
                update_status(
                    display_name,
                    "link",
                    Status.SUCCESS if dc_ok else Status.WARNING,
                    "qBittorrent ready" if dc_ok else f"qBittorrent failed ({dc_msg})",
                )

        if "bazarr" in keys:
            update_status("Bazarr", "link", Status.IN_PROGRESS, "Linking Sonarr/Radarr")
            bazarr_ok, bazarr_msg = configure_bazarr(
                keys["bazarr"], keys.get("sonarr"), keys.get("radarr")
            )
            update_status(
                "Bazarr",
                "link",
                Status.SUCCESS if bazarr_ok else Status.ERROR,
                "Linked" if bazarr_ok else f"Failed ({bazarr_msg})",
            )

        if (
            configure_js
            and "jellyseerr" in keys
            and jellyfin_ready
            and "radarr" in keys
            and "sonarr" in keys
        ):
            update_status("Jellyseerr", "link", Status.IN_PROGRESS, "Configuring")
            js_conf = {
                "username": config.admin_user,
                "password": config.admin_pass,
                "email": config.admin_email,
            }
            js_ok, message = configure_jellyseerr(
                js_conf, keys["radarr"], keys["sonarr"], config.server_ip
            )
            update_status(
                "Jellyseerr",
                "link",
                Status.SUCCESS if js_ok else Status.ERROR,
                "Linked" if js_ok else f"Failed ({message})",
            )
        elif configure_js:
            update_status("Jellyseerr", "link", Status.ERROR, "Missing dependencies")

        time.sleep(1)
        logging.info("--- Installer Script Session Complete ---")

    console.print("")
    console.print(render_next_steps_panel(config))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="ARR Stack Installer")
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Enable verbose (DEBUG) logging in arr_installer.log",
    )
    parser.add_argument(
        "-d",
        "--debug",
        action="store_true",
        help="Enable debug logging in arr_installer.log",
    )
    args = parser.parse_args()

    try:
        main(verbose=args.verbose, debug=args.debug)
    except KeyboardInterrupt:
        console.print("\n[dim]Installation cancelled by user.[/dim]")
        sys.exit(130)
    except Exception:
        logging.exception("Unhandled installer error.")
        console.print(
            "[bold red]The installer stopped unexpectedly.[/bold red] "
            "Check `arr_installer.log` for details."
        )
        sys.exit(1)
