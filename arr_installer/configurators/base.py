"""Shared readiness polling, API key discovery, and HTTP helpers."""

from __future__ import annotations

import time
import xml.etree.ElementTree as ET
from pathlib import Path

import httpx


def wait_for_file(path: Path, *, timeout: float = 90.0, interval: float = 1.0) -> Path:
    """Wait until a container-generated config file exists and is non-empty."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.exists() and path.stat().st_size > 0:
            return path
        time.sleep(interval)
    raise TimeoutError(f"Timed out waiting for config file: {path}")


def wait_for_http(
    url: str,
    *,
    timeout: float = 120.0,
    interval: float = 1.5,
) -> None:
    """Wait until an HTTP endpoint responds with status < 500."""
    deadline = time.monotonic() + timeout
    last_err: str = ""
    with httpx.Client(timeout=5.0, follow_redirects=True) as client:
        while time.monotonic() < deadline:
            try:
                resp = client.get(url)
                if resp.status_code < 500:
                    return
                last_err = f"HTTP {resp.status_code}"
            except httpx.HTTPError as exc:
                last_err = str(exc)
            time.sleep(interval)
    raise TimeoutError(f"Timed out waiting for {url} ({last_err})")


def read_arr_api_key(config_xml: Path) -> str:
    """Extract `<ApiKey>` from Radarr/Sonarr/Lidarr/Prowlarr `config.xml`."""
    tree = ET.parse(config_xml)
    root = tree.getroot()
    elem = root.find("ApiKey")
    if elem is None or not elem.text or not elem.text.strip():
        raise ValueError(f"Could not find <ApiKey> in {config_xml}")
    return elem.text.strip()
