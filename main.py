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
from pathlib import Path

import questionary
import requests
from rich.live import Live
from rich.markup import escape
from rich.panel import Panel

from api import (
    configure_download_client,
    configure_prowlarr_app,
    configure_prowlarr_flaresolverr,
)
from config import (
    SERVICE_DIRS,
    SERVICES,
    STATUS_ORDER,
    UPDATES_TOPIC,
    service_url,
    set_api_host,
)
from docker import (
    check_port_conflicts,
    create_docker_compose,
    create_folders,
    render_compose,
    run_docker,
)
from input import get_user_input, load_install_config
from models import InstallConfig
from services.arr_services import boot_and_auth_servarr
from services.bazarr import boot_and_auth_bazarr, configure_bazarr
from services.dashy import pre_configure_dashy
from services.jellyfin import boot_and_auth_jellyfin
from services.jellyseerr import boot_jellyseerr_bootstrap, configure_jellyseerr
from services.qbittorrent import pre_configure_qbittorrent
from services.updates import pre_configure_updates
from status import Status
from ui import (
    console,
    render_next_steps_panel,
    render_setup_summary,
    render_status,
)
from ui import info as status_info
from ui import pending as status_pending
from ui import success as status_success
from utils import SecretFilter, register_secret


def setup_logging(
    verbose: bool = False,
    debug: bool = False,
    log_to_file: bool = True,
):
    level = logging.DEBUG if verbose or debug else logging.INFO
    if log_to_file:
        handler = RotatingFileHandler(
            "arr_installer.log",
            maxBytes=5_000_000,
            backupCount=3,
            encoding="utf-8",
        )
        handler.addFilter(SecretFilter())
    else:
        # Dry runs must not write anything, including log files.
        handler = logging.NullHandler()
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=[handler],
        force=True,
    )
    logging.getLogger("urllib3").setLevel(logging.WARNING)


def check_prerequisites():
    """Check whether Docker, the daemon and Compose are available."""
    console.print("[yellow]Checking Docker availability...[/yellow]")

    try:
        result = subprocess.run(
            ["docker", "--version"],
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        )
        console.print(f"[green]Docker available: {result.stdout.strip()}[/green]")
    except (subprocess.CalledProcessError, FileNotFoundError, subprocess.TimeoutExpired):
        console.print(
            "[bold red]Error: Docker is not installed or not available in PATH.[/bold red]"
        )
        console.print(
            "[dim]Please install Docker and ensure it's running before proceeding.[/dim]"
        )
        sys.exit(1)

    try:
        result = subprocess.run(
            ["docker", "info", "--format", "{{.ServerVersion}}"],
            capture_output=True,
            text=True,
            check=True,
            timeout=60,
        )
        console.print(
            f"[green]Docker daemon running: {result.stdout.strip()}[/green]"
        )
    except (subprocess.CalledProcessError, FileNotFoundError, subprocess.TimeoutExpired):
        console.print(
            "[bold red]Error: the Docker daemon is not running or not reachable.[/bold red]"
        )
        console.print(
            "[dim]Start Docker Desktop or the Docker service and try again.[/dim]"
        )
        sys.exit(1)

    try:
        result = subprocess.run(
            ["docker", "compose", "version"],
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        )
        console.print(
            f"[green]Docker Compose available: {result.stdout.strip()}[/green]"
        )
    except (subprocess.CalledProcessError, FileNotFoundError, subprocess.TimeoutExpired):
        console.print("[bold red]Error: Docker Compose is not available.[/bold red]")
        console.print("[dim]Please ensure Docker Compose is installed.[/dim]")
        sys.exit(1)


def _confirm_compose_overwrite(install_path: Path, interactive: bool):
    compose_path = install_path / "docker-compose.yml"
    if not compose_path.exists():
        return

    console.print(
        f"[yellow]Warning: A docker-compose.yml file already exists at "
        f"{compose_path}[/yellow]"
    )
    if interactive:
        if not questionary.confirm(
            "Overwrite it? A .bak copy will be kept.",
            default=False,
        ).ask():
            console.print("[dim]Installation cancelled by user.[/dim]")
            sys.exit(0)
        return

    console.print(
        "[dim]Non-interactive mode: overwriting and keeping a .bak copy.[/dim]"
    )


def _preconfigure_dashy(config: InstallConfig, interactive: bool):
    if "dashy" not in config.selected_services:
        return

    dashy_config = config.install_path / SERVICE_DIRS["dashy"] / "conf.yml"
    if dashy_config.exists():
        if interactive and not questionary.confirm(
            "Dashy configuration already exists. Regenerate it?",
            default=False,
        ).ask():
            console.print("[dim]Keeping the existing Dashy configuration.[/dim]")
            return
        if not interactive:
            console.print(
                "[dim]Non-interactive mode: regenerating Dashy configuration "
                "with a .bak backup.[/dim]"
            )

    pre_configure_dashy(
        config.install_path,
        config.selected_services,
        config.server_ip,
        timezone=config.timezone,
        weather_city=config.weather_city,
        weather_api_key=config.weather_api_key,
    )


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


def build_status_data(config: InstallConfig) -> dict[str, dict]:
    """Builds the live status table using the shared service metadata."""
    data: dict[str, dict] = {}
    for key in STATUS_ORDER:
        if key not in config.selected_services:
            continue
        spec = SERVICES[key]
        entry = {
            "url": f"http://{config.server_ip}:{spec.port}",
            "api": status_pending("Pending"),
            "auth": status_pending("Pending"),
            "link": status_pending("Pending"),
        }
        if key == "jellyfin":
            entry["link"] = status_info("N/A")
        elif key == "jellyseerr":
            entry["auth"] = status_info("Uses Jellyfin")
        elif key == "flaresolverr":
            entry["api"] = status_info("Waiting for API")
            entry["auth"] = status_info("N/A")
        elif key == "jackett":
            entry["auth"] = status_info("Optional login")
            entry["link"] = status_info("Configure in Jackett")
        elif key == "qbittorrent":
            entry["auth"] = status_info("Admin login")
            entry["link"] = status_info("N/A")
        elif key == "ntfy":
            entry["url"] = f"http://{config.server_ip}:{spec.port}/{UPDATES_TOPIC}"
            entry["auth"] = status_info("N/A")
            entry["link"] = status_info("Updates feed")
        elif key == "dashy":
            entry["api"] = status_success("Configured")
            entry["auth"] = status_info("N/A")
            entry["link"] = status_info("Dashboard ready")
        data[spec.label] = entry
    return data


def _run_boot_phase(
    config: InstallConfig, update_status
) -> tuple[dict, dict[str, bool], list[str]]:
    keys: dict = {}
    results: dict[str, bool] = {}
    failures: list[str] = []
    selected = config.selected_services

    logging.info("Starting Phase 1: Boot and Initialization Threading...")
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as executor:
        futures = {}
        for key in ("prowlarr", "sonarr", "radarr"):
            if key in selected:
                futures[key] = executor.submit(
                    boot_and_auth_servarr,
                    key,
                    keys,
                    config.admin_user,
                    config.admin_pass,
                    update_status,
                )
        if "jellyfin" in selected:
            futures["jellyfin"] = executor.submit(
                boot_and_auth_jellyfin,
                config.admin_user,
                config.admin_pass,
                update_status,
            )
        if "jellyseerr" in selected:
            futures["jellyseerr"] = executor.submit(
                boot_jellyseerr_bootstrap, keys, update_status
            )
        if "bazarr" in selected:
            futures["bazarr"] = executor.submit(
                boot_and_auth_bazarr, keys, update_status
            )
        if "flaresolverr" in selected:
            spec = SERVICES["flaresolverr"]

            def check_fs(spec=spec) -> bool:
                update_status(
                    spec.label, "api", Status.IN_PROGRESS, "Waiting for API"
                )
                for _ in range(30):
                    try:
                        if (
                            requests.get(
                                service_url(spec.port, "/"), timeout=2
                            ).status_code
                            == 200
                        ):
                            update_status(
                                spec.label, "api", Status.SUCCESS, "Online"
                            )
                            return True
                    except Exception:
                        pass
                    time.sleep(2)
                update_status(spec.label, "api", Status.ERROR, "Boot failed")
                return False

            futures["flaresolverr"] = executor.submit(check_fs)

        if "jackett" in selected:
            spec = SERVICES["jackett"]

            def check_jackett(spec=spec) -> bool:
                update_status(
                    spec.label, "api", Status.IN_PROGRESS, "Waiting for WebUI"
                )
                for _ in range(45):
                    try:
                        code = requests.get(
                            service_url(spec.port, "/"), timeout=2
                        ).status_code
                        if code in (200, 401, 403):
                            update_status(
                                spec.label, "api", Status.SUCCESS, "WebUI online"
                            )
                            return True
                    except Exception:
                        pass
                    time.sleep(2)
                update_status(spec.label, "api", Status.ERROR, "Boot failed")
                return False

            futures["jackett"] = executor.submit(check_jackett)

        if "ntfy" in selected:
            spec = SERVICES["ntfy"]

            def check_ntfy(spec=spec) -> bool:
                update_status(
                    spec.label, "api", Status.IN_PROGRESS, "Waiting for feed"
                )
                for _ in range(30):
                    try:
                        code = requests.get(
                            service_url(spec.port, spec.healthcheck_path),
                            timeout=2,
                        ).status_code
                        if code == 200:
                            update_status(
                                spec.label, "api", Status.SUCCESS, "Feed online"
                            )
                            return True
                    except Exception:
                        pass
                    time.sleep(2)
                update_status(spec.label, "api", Status.ERROR, "Boot failed")
                return False

            futures["ntfy"] = executor.submit(check_ntfy)

        if "qbittorrent" in selected:
            spec = SERVICES["qbittorrent"]

            def check_qbit(spec=spec) -> bool:
                update_status(
                    spec.label, "api", Status.IN_PROGRESS, "Waiting for WebUI"
                )
                for _ in range(45):
                    try:
                        code = requests.get(
                            service_url(spec.port, "/"), timeout=2
                        ).status_code
                        if code in (200, 401, 403):
                            update_status(
                                spec.label, "api", Status.SUCCESS, "WebUI online"
                            )
                            return True
                    except Exception:
                        pass
                    time.sleep(2)
                update_status(spec.label, "api", Status.ERROR, "Boot failed")
                return False

            futures["qbittorrent"] = executor.submit(check_qbit)

        for name, future in futures.items():
            try:
                result = future.result()
            except Exception:
                logging.exception("[%s] Bootstrap thread failed.", name)
                result = False
            results[name] = bool(result)
            if not result:
                failures.append(SERVICES[name].label if name in SERVICES else name)

    return keys, results, failures


def _link_phase(
    config: InstallConfig,
    keys: dict,
    jellyfin_ready: bool,
    update_status,
) -> list[str]:
    failures: list[str] = []
    selected = config.selected_services
    include_fs = "flaresolverr" in selected
    include_qbit = "qbittorrent" in selected
    configure_js = "jellyseerr" in selected

    logging.info("Starting Phase 2: Inter-App Linking...")
    qbit_results: dict[str, tuple[bool, str]] = {}
    if include_qbit:
        for app_id in ("sonarr", "radarr", "prowlarr"):
            if app_id not in keys:
                continue
            qbit_results[app_id] = configure_download_client(
                app_id,
                keys[app_id],
                config.admin_user,
                config.admin_pass,
            )
            if not qbit_results[app_id][0]:
                failures.append(
                    f"qBittorrent download client ({SERVICES[app_id].label})"
                )

    def qbit_label(app_id: str) -> str:
        result = qbit_results.get(app_id)
        if result is None:
            return ""
        dc_ok, dc_msg = result
        return (
            " | qBittorrent ready"
            if dc_ok
            else f" | qBittorrent failed ({dc_msg})"
        )

    linked_via_prowlarr: set[str] = set()
    if "prowlarr" in keys:
        update_status("Prowlarr", "link", Status.IN_PROGRESS, "Linking services")
        linked_all = True

        for app_id in ("sonarr", "radarr"):
            if app_id not in keys:
                continue
            app_label = SERVICES[app_id].label
            ok, message = configure_prowlarr_app(
                keys["prowlarr"], app_id, keys[app_id]
            )
            linked_all &= ok
            linked_via_prowlarr.add(app_id)
            if not ok:
                failures.append(f"Prowlarr -> {app_label}")
            status_str = (
                "Linked" if ok else f"Failed ({message})"
            ) + qbit_label(app_id)
            update_status(
                app_label,
                "link",
                Status.SUCCESS if ok else Status.ERROR,
                status_str,
            )

        if include_fs:
            ok, message = configure_prowlarr_flaresolverr(keys["prowlarr"])
            linked_all &= ok
            if not ok:
                failures.append("Prowlarr -> FlareSolverr")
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

    for app_id in ("sonarr", "radarr"):
        if app_id not in keys or app_id in linked_via_prowlarr:
            continue
        result = qbit_results.get(app_id)
        display_name = SERVICES[app_id].label
        if result is None:
            update_status(display_name, "link", Status.INFO, "No extra links")
            continue
        dc_ok, dc_msg = result
        update_status(
            display_name,
            "link",
            Status.SUCCESS if dc_ok else Status.WARNING,
            "qBittorrent ready" if dc_ok else f"qBittorrent failed ({dc_msg})",
        )

    if "bazarr" in selected:
        if "bazarr" not in keys:
            update_status("Bazarr", "link", Status.ERROR, "Boot failed")
        else:
            update_status(
                "Bazarr", "link", Status.IN_PROGRESS, "Linking Sonarr/Radarr"
            )
            bazarr_ok, bazarr_msg = configure_bazarr(
                keys["bazarr"], keys.get("sonarr"), keys.get("radarr")
            )
            if not bazarr_ok:
                failures.append("Bazarr linking")
            update_status(
                "Bazarr",
                "link",
                Status.SUCCESS if bazarr_ok else Status.ERROR,
                "Linked" if bazarr_ok else f"Failed ({bazarr_msg})",
            )

    if configure_js:
        if (
            "jellyseerr" in keys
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
            if not js_ok:
                failures.append("Jellyseerr linking")
            update_status(
                "Jellyseerr",
                "link",
                Status.SUCCESS if js_ok else Status.ERROR,
                "Linked" if js_ok else f"Failed ({message})",
            )
        else:
            update_status("Jellyseerr", "link", Status.ERROR, "Missing dependencies")
            failures.append("Jellyseerr dependencies")

    return failures


def _print_failures(failures: list[str]):
    console.print(
        Panel(
            "\n".join(f"- {failure}" for failure in failures),
            title="Completed with issues",
            border_style="yellow",
        )
    )
    console.print(
        "[dim]Review the messages above and arr_installer.log for details.[/dim]"
    )


def main(
    verbose: bool = False,
    debug: bool = False,
    config_file: Path | None = None,
    generate_only: bool = False,
    dry_run: bool = False,
) -> int:
    setup_logging(
        verbose=verbose, debug=debug, log_to_file=not dry_run
    )
    logging.info("--- Starting Installer Script Session ---")
    interactive = config_file is None

    if not dry_run and not generate_only:
        check_prerequisites()

    try:
        if config_file:
            config = load_install_config(
                config_file, create_path=not dry_run
            )
            console.print(render_setup_summary(config))
        else:
            config = get_user_input(dry_run=dry_run)
    except ValueError as exc:
        console.print(f"[bold red]{escape(str(exc))}[/bold red]")
        return 2

    register_secret(config.admin_pass)
    register_secret(config.weather_api_key or "")
    set_api_host(config.server_ip if config.bind_ip else "localhost")

    if dry_run:
        print(render_compose(config))
        console.print(
            "[dim]Dry run: no files were written and Docker was not called.[/dim]"
        )
        return 0

    install_path = config.install_path
    selected_services = config.selected_services
    include_qbit = "qbittorrent" in selected_services

    if not generate_only and not check_port_conflicts(config, interactive):
        return 1

    _confirm_compose_overwrite(install_path, interactive)
    _warn_windows_sqlite()

    create_folders(install_path, selected_services)
    if include_qbit:
        pre_configure_qbittorrent(
            install_path,
            config.admin_user,
            config.admin_pass,
            stop_running=not generate_only,
        )
    _preconfigure_dashy(config, interactive)
    pre_configure_updates(install_path, selected_services)

    create_docker_compose(config)

    if generate_only:
        console.print(
            "[green]Files generated successfully. "
            "Docker was not started (--generate-only).[/green]"
        )
        console.print(render_next_steps_panel(config))
        return 0

    run_docker(install_path, interactive)

    console.print("")
    console.print(
        Panel.fit(
            "[bold cyan]Booting Services[/bold cyan]\n"
            "[dim]Waiting for containers and APIs to come online...[/dim]",
            border_style="bright_blue",
        )
    )

    status_data = build_status_data(config)
    status_lock = threading.Lock()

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

    with Live(generate_table(), refresh_per_second=4) as live:

        def update_status(app, col, state, label):
            with status_lock:
                status_data[app][col] = {"state": state, "label": label}
                live.update(generate_table())

        keys, boot_results, failures = _run_boot_phase(config, update_status)

        console.print("")
        console.print(
            Panel.fit(
                "[bold yellow]Linking Services[/bold yellow]\n"
                "[dim]Configuring inter-app connections...[/dim]",
                border_style="yellow",
            )
        )
        failures.extend(
            _link_phase(
                config,
                keys,
                jellyfin_ready=boot_results.get("jellyfin", False),
                update_status=update_status,
            )
        )

        time.sleep(1)
        logging.info("--- Installer Script Session Complete ---")

    console.print("")
    console.print(render_next_steps_panel(config))

    if failures:
        _print_failures(failures)
        return 1
    return 0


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
    parser.add_argument(
        "--config",
        type=Path,
        metavar="FILE",
        help="YAML file with installation settings (non-interactive mode)",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--generate-only",
        action="store_true",
        help="Generate folders and configuration without starting Docker",
    )
    mode.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the generated Compose file without writing anything",
    )
    args = parser.parse_args()

    try:
        sys.exit(
            main(
                verbose=args.verbose,
                debug=args.debug,
                config_file=args.config,
                generate_only=args.generate_only,
                dry_run=args.dry_run,
            )
        )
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
