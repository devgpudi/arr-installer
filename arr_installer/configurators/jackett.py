"""Jackett configurator: API key discovery and FlareSolverr wiring."""

from __future__ import annotations

import json
import time
from pathlib import Path

import httpx
from rich.console import Console

from arr_installer.configurators.base import wait_for_http
from arr_installer.constants import CONFIG_DIR, FLARESOLVERR_URL

# LinuxServer's Jackett image stores ServerConfig.json inside /config/Jackett,
# but older images and manual installs may use a lowercase directory.
_SERVER_CONFIG_CANDIDATES = (
    Path("Jackett") / "ServerConfig.json",
    Path("jackett") / "ServerConfig.json",
    Path("ServerConfig.json"),
)


def find_jackett_server_config(
    config_dir: Path,
    *,
    timeout: float = 90.0,
    interval: float = 1.0,
) -> Path:
    """Wait for Jackett's ServerConfig.json and return its path."""
    deadline = time.monotonic() + timeout
    jackett_dir = config_dir / "jackett"
    while time.monotonic() < deadline:
        for rel in _SERVER_CONFIG_CANDIDATES:
            candidate = jackett_dir / rel
            if candidate.exists() and candidate.stat().st_size > 0:
                return candidate
        time.sleep(interval)
    raise TimeoutError(f"Timed out waiting for Jackett ServerConfig.json under {jackett_dir}")


def read_jackett_api_key(server_config: Path) -> str:
    """Extract the Jackett API key from ServerConfig.json."""
    data = json.loads(server_config.read_text(encoding="utf-8"))
    api_key = str(data.get("APIKey", "")).strip()
    if not api_key:
        raise ValueError(f"Could not find APIKey in {server_config}")
    return api_key


def update_jackett_flaresolverr(
    http: httpx.Client,
    base_url: str,
    api_key: str,
    flaresolverr_url: str,
    *,
    max_timeout_ms: int = 60_000,
) -> bool:
    """Point Jackett at FlareSolverr through its server-config API."""
    params = {"apikey": api_key}
    cfg_resp = http.get(f"{base_url}/api/v2.0/server/config", params=params)
    cfg_resp.raise_for_status()
    config = cfg_resp.json()

    new_url = flaresolverr_url.rstrip("/")
    if config.get("flaresolverrurl") == new_url and (
        not new_url or config.get("flaresolverr_maxtimeout") == max_timeout_ms
    ):
        return False

    config["flaresolverrurl"] = new_url
    if new_url:
        config["flaresolverr_maxtimeout"] = max_timeout_ms
    try:
        update_resp = http.post(
            f"{base_url}/api/v2.0/server/config",
            params=params,
            json=config,
        )
        update_resp.raise_for_status()
    except httpx.TransportError:
        # Jackett restarts its web host right after saving this setting, so the
        # connection may drop before the response is flushed. The new values
        # are persisted before the restart.
        return True
    return True


def configure_jackett(
    *,
    console: Console,
    config_dir: Path = CONFIG_DIR,
    base_url: str = "http://127.0.0.1:9117",
    flaresolverr_url: str | None = FLARESOLVERR_URL,
    client: httpx.Client | None = None,
    skip_wait: bool = False,
) -> str:
    """Discover Jackett's API key and optionally wire it to FlareSolverr.

    Returns the Jackett API key, or an empty string when Jackett's config
    could not be found (the rest of the deployment can still continue).
    """
    try:
        server_config = find_jackett_server_config(config_dir, timeout=0.1 if skip_wait else 90.0)
        api_key = read_jackett_api_key(server_config)
    except (TimeoutError, OSError, ValueError) as exc:
        console.print(f"[yellow]![/yellow] Jackett not configured: {exc}")
        return ""

    if not skip_wait:
        wait_for_http(f"{base_url}/", timeout=120.0)

    own_client = client is None
    http = client or httpx.Client(timeout=20.0)
    try:
        flaresolverr_note = ""
        if flaresolverr_url is not None:
            try:
                changed = update_jackett_flaresolverr(
                    http, base_url, api_key, flaresolverr_url
                )
                if changed and not skip_wait:
                    wait_for_http(f"{base_url}/", timeout=60.0)
                if flaresolverr_url:
                    flaresolverr_note = f", FlareSolverr={flaresolverr_url}"
                else:
                    flaresolverr_note = ", FlareSolverr disabled"
            except (httpx.HTTPError, ValueError) as exc:
                console.print(
                    f"[yellow]![/yellow] Could not configure FlareSolverr in Jackett: {exc}"
                )

        console.print(
            "[green]✓[/green] Jackett configured "
            f"(API key discovered, WebUI=[cyan]{base_url}[/cyan]{flaresolverr_note})."
        )
        return api_key
    finally:
        if own_client:
            http.close()
