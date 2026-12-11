"""Prowlarr auto-configurator: syncs Radarr, Sonarr, and Lidarr automatically."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
from rich.console import Console

from arr_installer.configurators.arr_common import ArrApiClient
from arr_installer.configurators.base import (
    read_arr_api_key,
    wait_for_file,
    wait_for_http,
)
from arr_installer.constants import CONFIG_DIR, FLARESOLVERR_URL, JACKETT_URL
from arr_installer.models import IndexerSpec

_PROWLARR_APP_SPECS: dict[str, tuple[str, str, str]] = {
    # app_id -> (implementation_name, display_name, internal_url)
    "radarr": ("Radarr", "Radarr", "http://radarr:7878"),
    "sonarr": ("Sonarr", "Sonarr", "http://sonarr:8989"),
    "lidarr": ("Lidarr", "Lidarr", "http://lidarr:8686"),
}


def _upsert_indexers(
    api: ArrApiClient,
    indexers: list[IndexerSpec],
    console: Console,
) -> list[str]:
    """Register or update user-selected torrent indexers in Prowlarr."""
    if not indexers:
        return []

    existing_indexers: list[dict[str, Any]] = api.get("indexer")
    schemas: list[dict[str, Any]] = api.get("indexer/schema")
    app_profiles: list[dict[str, Any]] = api.get("appprofile")
    default_profile_id = int(app_profiles[0]["id"]) if app_profiles else 1

    configured: list[str] = []
    for spec in indexers:
        existing = next(
            (
                idx
                for idx in existing_indexers
                if str(idx.get("name", "")).lower() == spec.display_name.lower()
            ),
            None,
        )

        if existing is not None:
            payload = dict(existing)
        else:
            schema = next(
                (
                    s
                    for s in schemas
                    if str(s.get("name", "")).lower() == spec.schema_name.lower()
                ),
                None,
            )
            if schema is None:
                console.print(
                    f"[yellow]![/yellow] Prowlarr indexer schema '{spec.schema_name}' not found; skipping."
                )
                continue
            payload = dict(schema)

        payload["name"] = spec.display_name
        payload["enable"] = True
        if not payload.get("appProfileId"):
            payload["appProfileId"] = default_profile_id

        # Populate baseUrl (for custom Torznab or Cardigann public sites) and apiKey
        default_urls = payload.get("indexerUrls") or []
        updated_fields = []
        for field_obj in payload.get("fields", []):
            item = dict(field_obj)
            fname = item.get("name")
            if fname == "apiKey" and spec.api_key:
                item["value"] = spec.api_key
            elif fname == "apiPath" and spec.api_path:
                item["value"] = spec.api_path
            elif fname == "baseUrl":
                if spec.base_url:
                    item["value"] = spec.base_url
                elif not item.get("value") and default_urls and default_urls[0]:
                    item["value"] = default_urls[0]
            updated_fields.append(item)
        payload["fields"] = updated_fields

        endpoint = (
            f"indexer/{existing['id']}" if existing is not None else "indexer"
        )
        try:
            if existing is not None:
                api.put(endpoint, payload)
            else:
                api.post(endpoint, payload)
            configured.append(spec.display_name)
        except httpx.HTTPStatusError as exc:
            # Retry with forceSave=true if live indexer test failed (e.g. mirror/Cloudflare hiccup)
            if exc.response.status_code == 400:
                force_ep = f"{endpoint}?forceSave=true"
                if existing is not None:
                    api.put(force_ep, payload)
                else:
                    api.post(force_ep, payload)
                configured.append(f"{spec.display_name} (saved; check key/mirror)")
            else:
                raise

    return configured


def _ensure_flaresolverr_proxy(
    api: ArrApiClient,
    host: str,
    console: Console,
) -> bool:
    """Create or update the FlareSolverr indexer proxy in Prowlarr."""
    try:
        proxies: list[dict[str, Any]] = api.get("indexerproxy")
        schemas: list[dict[str, Any]] = api.get("indexerproxy/schema")
    except httpx.HTTPError as exc:
        console.print(
            f"[yellow]![/yellow] Could not read Prowlarr indexer proxies: {exc}"
        )
        return False

    schema = next(
        (s for s in schemas if s.get("implementation") == "FlareSolverr"),
        None,
    )
    if schema is None:
        console.print(
            "[yellow]![/yellow] Prowlarr FlareSolverr proxy schema not found; skipping."
        )
        return False

    existing = next(
        (p for p in proxies if p.get("implementation") == "FlareSolverr"),
        None,
    )
    payload = dict(existing) if existing is not None else dict(schema)
    payload["name"] = "FlareSolverr"

    for field_obj in payload.get("fields", []):
        if field_obj.get("name") == "host":
            field_obj["value"] = host.rstrip("/")
        elif field_obj.get("name") == "requestTimeout":
            field_obj["value"] = 60

    try:
        if existing is not None:
            api.put(f"indexerproxy/{existing['id']}", payload)
        else:
            api.post("indexerproxy", payload)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code != 400:
            console.print(
                f"[yellow]![/yellow] Could not save Prowlarr FlareSolverr proxy: {exc}"
            )
            return False
        # Retry with forceSave=true if Prowlarr's live proxy test failed
        try:
            if existing is not None:
                api.put(f"indexerproxy/{existing['id']}?forceSave=true", payload)
            else:
                api.post("indexerproxy?forceSave=true", payload)
        except httpx.HTTPError as force_exc:
            console.print(
                f"[yellow]![/yellow] Could not save Prowlarr FlareSolverr proxy: {force_exc}"
            )
            return False
    except httpx.HTTPError as exc:
        console.print(
            f"[yellow]![/yellow] Could not save Prowlarr FlareSolverr proxy: {exc}"
        )
        return False
    return True


def _ensure_jackett_bridge(
    api: ArrApiClient,
    jackett_api_key: str,
    jackett_url: str,
    console: Console,
) -> list[str]:
    """Expose Jackett's all-indexers Torznab feed inside Prowlarr."""
    return _upsert_indexers(
        api,
        [
            IndexerSpec(
                schema_name="Generic Torznab",
                display_name="Jackett",
                api_key=jackett_api_key,
                base_url=jackett_url.rstrip("/"),
                api_path="/api/v2.0/indexers/all/results/torznab/api",
            )
        ],
        console,
    )


def _remove_flaresolverr_proxy(api: ArrApiClient, console: Console) -> None:
    """Delete the Prowlarr FlareSolverr proxy when the app is removed."""
    try:
        proxies: list[dict[str, Any]] = api.get("indexerproxy")
        for proxy in proxies:
            if proxy.get("implementation") == "FlareSolverr":
                api.delete(f"indexerproxy/{proxy['id']}")
    except httpx.HTTPError as exc:
        console.print(
            f"[yellow]![/yellow] Could not remove Prowlarr FlareSolverr proxy: {exc}"
        )


def _remove_jackett_bridge(api: ArrApiClient, console: Console) -> None:
    """Delete the synthetic Jackett Torznab indexer from Prowlarr."""
    try:
        indexers: list[dict[str, Any]] = api.get("indexer")
        for indexer in indexers:
            if str(indexer.get("name", "")).lower() == "jackett":
                api.delete(f"indexer/{indexer['id']}")
    except httpx.HTTPError as exc:
        console.print(
            f"[yellow]![/yellow] Could not remove Prowlarr Jackett indexer: {exc}"
        )


def configure_prowlarr(
    *,
    arr_api_keys: dict[str, str],
    removed_apps: list[str] | None = None,
    admin_creds: tuple[str, str] | None = None,
    indexers: list[IndexerSpec] | None = None,
    flaresolverr_url: str | None = None,
    jackett_api_key: str | None = None,
    jackett_url: str = JACKETT_URL,
    console: Console,
    config_dir: Path = CONFIG_DIR,
    base_url: str = "http://127.0.0.1:9696",
    client: httpx.Client | None = None,
    skip_wait: bool = False,
) -> str:
    """Sync enabled *arr applications into Prowlarr (and remove disabled ones)."""
    xml_path = config_dir / "prowlarr" / "config.xml"
    if not skip_wait:
        wait_for_file(xml_path, timeout=90.0)
        wait_for_http(f"{base_url}/ping", timeout=120.0)

    api_key = read_arr_api_key(xml_path)
    synced: list[str] = []
    added_indexers: list[str] = []
    flaresolverr_configured = False
    jackett_configured: list[str] = []
    jackett_removed = False

    with ArrApiClient(base_url, api_key, api_version="v1", client=client) as api:
        if admin_creds and admin_creds[1]:
            api.configure_host_auth(admin_creds[0], admin_creds[1])
        existing_apps: list[dict[str, Any]] = api.get("applications")
        schemas: list[dict[str, Any]] | None = None

        # Remove stale sync entries for apps that were unticked
        for removed_id in removed_apps or []:
            if removed_id not in _PROWLARR_APP_SPECS:
                continue
            impl_name, _, _ = _PROWLARR_APP_SPECS[removed_id]
            for existing in existing_apps:
                if existing.get("implementation") == impl_name:
                    api.delete(f"applications/{existing['id']}")

        # Upsert each enabled *arr app
        for app_id, app_key in arr_api_keys.items():
            if app_id not in _PROWLARR_APP_SPECS or not app_key:
                continue
            impl_name, display_name, internal_url = _PROWLARR_APP_SPECS[app_id]
            existing = next(
                (a for a in existing_apps if a.get("implementation") == impl_name),
                None,
            )
            if existing is not None:
                payload = dict(existing)
            else:
                if schemas is None:
                    schemas = api.get("applications/schema")
                schema = next(
                    (s for s in schemas if s.get("implementation") == impl_name),
                    None,
                )
                if schema is None:
                    console.print(
                        f"[yellow]![/yellow] Prowlarr schema for {impl_name} not found; skipping."
                    )
                    continue
                payload = dict(schema)

            payload["name"] = display_name
            payload["syncLevel"] = "fullSync"

            overrides = {
                "prowlarrUrl": "http://prowlarr:9696",
                "baseUrl": internal_url,
                "apiKey": app_key,
            }
            new_fields = []
            for field_obj in payload.get("fields", []):
                item = dict(field_obj)
                if item.get("name") in overrides:
                    item["value"] = overrides[item["name"]]
                new_fields.append(item)
            payload["fields"] = new_fields

            if existing is not None:
                api.put(f"applications/{existing['id']}", payload)
            else:
                api.post("applications", payload)
            synced.append(display_name)

        added_indexers = _upsert_indexers(api, indexers or [], console)

        if flaresolverr_url:
            flaresolverr_configured = _ensure_flaresolverr_proxy(
                api, flaresolverr_url, console
            )
        elif "flaresolverr" in (removed_apps or []):
            _remove_flaresolverr_proxy(api, console)

        if jackett_api_key:
            jackett_configured = _ensure_jackett_bridge(
                api, jackett_api_key, jackett_url, console
            )
        elif "jackett" in (removed_apps or []):
            _remove_jackett_bridge(api, console)
            jackett_removed = True

        if (added_indexers or jackett_configured or jackett_removed) and synced:
            try:
                api.post("command", {"name": "ApplicationIndexerSync"})
            except httpx.HTTPError:
                pass

    details: list[str] = []
    if synced:
        details.append(f"synced: {', '.join(synced)}")
    if added_indexers:
        details.append(f"indexers: {', '.join(added_indexers)}")
    if flaresolverr_configured:
        details.append(f"FlareSolverr proxy: {FLARESOLVERR_URL}")
    if jackett_configured:
        details.append(f"Jackett feed: {jackett_url}")
    console.print(
        "[green]✓[/green] Prowlarr configured"
        + (f" ({'; '.join(details)})." if details else ".")
    )
    return api_key
