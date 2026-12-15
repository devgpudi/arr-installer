# Bazarr service setup
import logging
import re
import subprocess
import time

import requests

from config import SERVICES, service_url
from status import Status


def wait_for_bazarr_and_get_key() -> str | None:
    spec = SERVICES["bazarr"]
    logging.info("[Bazarr] Waiting for config.yaml and API key...")
    key = None
    for _ in range(60):
        try:
            output = subprocess.check_output(
                [
                    "docker",
                    "exec",
                    spec.container_name,
                    "cat",
                    "/config/config/config.yaml",
                ],
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=15,
            )
            match = re.search(
                r"^\s*apikey:\s*[\"']?([^\"'\s]+)", output, re.MULTILINE
            )
            if match:
                key = match.group(1).strip()
        except Exception:
            key = None

        if key:
            try:
                response = requests.get(
                    service_url(spec.port, "/api/system/status"),
                    headers={"X-API-KEY": key},
                    timeout=3,
                )
                if response.status_code == 200:
                    logging.info("[Bazarr] API is online.")
                    return key
            except Exception:
                pass
        time.sleep(2)

    logging.error("[Bazarr] Timed out waiting for the API key.")
    return None


def boot_and_auth_bazarr(keys: dict, update_fn) -> bool:
    spec = SERVICES["bazarr"]
    update_fn(spec.label, "api", Status.IN_PROGRESS, "Waiting for API")
    key = wait_for_bazarr_and_get_key()
    if not key:
        update_fn(spec.label, "api", Status.ERROR, "Boot failed")
        return False

    keys["bazarr"] = key
    update_fn(spec.label, "api", Status.SUCCESS, "Online")
    update_fn(spec.label, "auth", Status.INFO, "API key found")
    return True


def _post_settings(api_key: str, data: list[tuple[str, str]]) -> bool:
    spec = SERVICES["bazarr"]
    try:
        response = requests.post(
            service_url(spec.port, "/api/system/settings"),
            headers={"X-API-KEY": api_key},
            data=data,
            timeout=15,
        )
    except Exception:
        logging.exception("[Bazarr] Exception while saving settings.")
        return False

    if response.status_code in (200, 204):
        return True
    logging.error(
        "[Bazarr] Failed saving settings. HTTP %s: %s",
        response.status_code,
        response.text,
    )
    return False


def configure_bazarr(
    bazarr_key: str,
    sonarr_key: str | None = None,
    radarr_key: str | None = None,
) -> tuple[bool, str]:
    sonarr = SERVICES["sonarr"]
    radarr = SERVICES["radarr"]
    logging.info("[Bazarr] Linking Sonarr/Radarr...")
    general = [("section", "general")]
    if sonarr_key:
        general.append(("settings-general-use_sonarr", "true"))
    if radarr_key:
        general.append(("settings-general-use_radarr", "true"))
    if not _post_settings(bazarr_key, general):
        return False, "General settings"

    if sonarr_key and not _post_settings(
        bazarr_key,
        [
            ("section", "sonarr"),
            ("settings-sonarr-ip", sonarr.container_name),
            ("settings-sonarr-port", str(sonarr.port)),
            ("settings-sonarr-apikey", sonarr_key),
            ("settings-sonarr-baseurl", "/"),
        ],
    ):
        return False, "Sonarr settings"

    if radarr_key and not _post_settings(
        bazarr_key,
        [
            ("section", "radarr"),
            ("settings-radarr-ip", radarr.container_name),
            ("settings-radarr-port", str(radarr.port)),
            ("settings-radarr-apikey", radarr_key),
            ("settings-radarr-baseurl", "/"),
        ],
    ):
        return False, "Radarr settings"

    logging.info("[Bazarr] Sonarr/Radarr connections saved.")
    return True, ""
