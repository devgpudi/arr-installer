# Jellyseerr/Seerr service setup
import json
import logging
import subprocess
import time

import requests

from api import ensure_servarr_root_folder, get_servarr_defaults
from config import ROOT_FOLDERS, SERVICES, service_url
from status import Status

from .jellyfin import create_jellyfin_default_libraries, get_jellyfin_libraries


def _read_jellyseerr_key() -> str | None:
    spec = SERVICES["jellyseerr"]
    try:
        output = subprocess.check_output(
            [
                "docker",
                "exec",
                spec.container_name,
                "cat",
                "/app/config/settings.json",
            ],
            stderr=subprocess.DEVNULL,
            timeout=15,
        )
        settings = json.loads(output)
        return settings.get("main", {}).get("apiKey") or settings.get("apiKey")
    except Exception:
        return None


def wait_for_jellyseerr_and_get_key() -> str | None:
    spec = SERVICES["jellyseerr"]
    logging.info("[Jellyseerr] Waiting for public settings endpoint...")
    last_status = None
    last_error = None

    for _ in range(120):
        try:
            response = requests.get(
                service_url(spec.port, "/api/v1/settings/public"), timeout=3
            )
            last_status = response.status_code
            if response.status_code == 200:
                key = _read_jellyseerr_key()
                logging.info(
                    "[Jellyseerr] Public API is online. "
                    "initialized=%s, apiKeyPresent=%s",
                    response.json().get("initialized", False),
                    bool(key),
                )
                return key
        except Exception as exc:
            last_error = exc
        time.sleep(2)

    logging.error(
        "[Jellyseerr] Timed out waiting for public settings. "
        "Last status=%s Last error=%s",
        last_status,
        last_error,
    )
    return None


def boot_jellyseerr_bootstrap(keys: dict, update_fn) -> bool:
    spec = SERVICES["jellyseerr"]
    app_id, display_name = "jellyseerr", spec.label
    update_fn(display_name, "api", Status.IN_PROGRESS, "Waiting for API")
    key = wait_for_jellyseerr_and_get_key()

    if key is not None:
        keys[app_id] = key
        update_fn(display_name, "api", Status.SUCCESS, "Online")
        update_fn(display_name, "auth", Status.INFO, "Uses Jellyfin")
        return True

    try:
        response = requests.get(
            service_url(spec.port, "/api/v1/settings/public"), timeout=3
        )
        if response.status_code == 200:
            logging.info(
                "[Jellyseerr] Proceeding without API key; "
                "bootstrap mode detected."
            )
            keys[app_id] = ""
            update_fn(display_name, "api", Status.SUCCESS, "Online")
            update_fn(display_name, "auth", Status.INFO, "Bootstrap mode")
            return True
    except Exception:
        pass

    update_fn(display_name, "api", Status.ERROR, "Boot failed")
    return False


def create_jellyseerr_session(jellyfin_config: dict) -> requests.Session | None:
    spec = SERVICES["jellyseerr"]
    jellyfin = SERVICES["jellyfin"]
    logging.info("[Jellyseerr] Creating authenticated session via Jellyfin login...")
    session = requests.Session()
    payload = {
        "username": jellyfin_config["username"],
        "password": jellyfin_config["password"],
        "hostname": jellyfin.container_name,
        "port": jellyfin.port,
        "useSsl": False,
        "urlBase": "",
        "email": jellyfin_config["email"],
        "serverType": 2,
    }

    response = session.post(
        service_url(spec.port, "/api/v1/auth/jellyfin"), json=payload, timeout=15
    )
    if response.status_code != 200:
        logging.error(
            "[Jellyseerr] Jellyfin auth bootstrap failed. HTTP %s: %s",
            response.status_code,
            response.text,
        )
        return None

    if "connect.sid" not in session.cookies.get_dict():
        logging.error("[Jellyseerr] Jellyfin auth did not return a session cookie.")
        return None

    return session


def _upsert_setting(
    session: requests.Session, collection_url: str, payload: dict
):
    """Creates a Radarr/Sonarr entry or updates the matching existing one."""
    try:
        existing = session.get(collection_url, timeout=15)
        if existing.status_code == 200:
            items = existing.json()
            if isinstance(items, list):
                match = next(
                    (item for item in items if item.get("name") == payload["name"]),
                    None,
                )
                if match is None:
                    match = next(
                        (
                            item
                            for item in items
                            if item.get("hostname") == payload["hostname"]
                            and int(item.get("port", 0)) == int(payload["port"])
                        ),
                        None,
                    )
                if match and match.get("id") is not None:
                    updated = session.put(
                        f"{collection_url}/{match['id']}", json=payload, timeout=15
                    )
                    if updated.status_code in (200, 201, 204):
                        return updated
                    logging.error(
                        "[Jellyseerr] Failed updating %s. HTTP %s: %s",
                        payload["name"],
                        updated.status_code,
                        updated.text,
                    )
                    return updated
    except Exception as exc:
        logging.warning(
            "[Jellyseerr] Could not check existing %s settings: %s",
            payload["name"],
            exc,
        )

    return session.post(collection_url, json=payload, timeout=15)


def configure_jellyseerr(
    jellyfin_config: dict,
    radarr_key: str,
    sonarr_key: str,
    server_ip: str,
) -> tuple[bool, str]:
    jellyseerr = SERVICES["jellyseerr"]
    jellyfin = SERVICES["jellyfin"]
    radarr = SERVICES["radarr"]
    sonarr = SERVICES["sonarr"]
    logging.info("[Jellyseerr] Injecting server configurations...")
    try:
        public = requests.get(
            service_url(jellyseerr.port, "/api/v1/settings/public"), timeout=5
        )
        initialized = public.status_code == 200 and public.json().get(
            "initialized", False
        )
    except Exception:
        initialized = False

    ensure_servarr_root_folder(
        "radarr", radarr_key, ROOT_FOLDERS["radarr"]
    )
    ensure_servarr_root_folder(
        "sonarr", sonarr_key, ROOT_FOLDERS["sonarr"]
    )

    radarr_defaults = get_servarr_defaults("radarr", radarr_key)
    sonarr_defaults = get_servarr_defaults("sonarr", sonarr_key)
    create_jellyfin_default_libraries(
        jellyfin_config["username"], jellyfin_config["password"]
    )
    libraries = get_jellyfin_libraries(
        jellyfin_config["username"], jellyfin_config["password"]
    )

    session = create_jellyseerr_session(jellyfin_config)
    if session is None:
        return False, "Auth Err"

    jellyfin_payload = {
        "hostname": jellyfin.container_name,
        "port": jellyfin.port,
        "externalHostname": f"http://{server_ip}:{jellyfin.port}",
        "adminUser": jellyfin_config["username"],
        "adminPass": jellyfin_config["password"],
    }
    jellyfin_response = session.post(
        service_url(jellyseerr.port, "/api/v1/settings/jellyfin"),
        json=jellyfin_payload,
        timeout=15,
    )
    if jellyfin_response.status_code not in (200, 201):
        logging.error(
            "[Jellyseerr] Jellyfin settings failed. HTTP %s: %s",
            jellyfin_response.status_code,
            jellyfin_response.text,
        )
        return False, f"JF Err: {jellyfin_response.status_code}"

    if libraries:
        sync_response = session.get(
            service_url(jellyseerr.port, "/api/v1/settings/jellyfin/library"),
            params={"sync": "true"},
            timeout=15,
        )
        if sync_response.status_code == 200:
            available = sync_response.json()
            desired_names = set(libraries)
            enable_ids = [
                str(library["id"])
                for library in available
                if library.get("name") in desired_names and library.get("id")
            ]
            if enable_ids:
                enable_response = session.get(
                    service_url(
                        jellyseerr.port, "/api/v1/settings/jellyfin/library"
                    ),
                    params={"enable": ",".join(enable_ids)},
                    timeout=15,
                )
                if enable_response.status_code not in (200, 204):
                    return False, f"JF Lib Err: {enable_response.status_code}"

    radarr_payload = {
        "name": "Radarr",
        "hostname": radarr.container_name,
        "port": radarr.port,
        "apiKey": radarr_key,
        "useSsl": False,
        "baseUrl": "",
        "activeProfileId": radarr_defaults["profile_id"],
        "activeProfileName": radarr_defaults["profile_name"],
        "activeDirectory": radarr_defaults["root_folder"],
        "is4k": False,
        "minimumAvailability": "released",
        "isDefault": True,
        "externalUrl": f"http://{server_ip}:{radarr.port}",
        "syncEnabled": True,
        "preventSearch": False,
    }
    radarr_response = _upsert_setting(
        session,
        service_url(jellyseerr.port, "/api/v1/settings/radarr"),
        radarr_payload,
    )
    if radarr_response.status_code not in (200, 201):
        return False, f"Radarr Err: {radarr_response.status_code}"

    sonarr_payload = {
        "name": "Sonarr",
        "hostname": sonarr.container_name,
        "port": sonarr.port,
        "apiKey": sonarr_key,
        "useSsl": False,
        "baseUrl": "",
        "activeProfileId": sonarr_defaults["profile_id"],
        "activeProfileName": sonarr_defaults["profile_name"],
        "activeDirectory": sonarr_defaults["root_folder"],
        "activeLanguageProfileId": sonarr_defaults["language_profile_id"],
        "activeAnimeProfileId": sonarr_defaults["profile_id"],
        "activeAnimeProfileName": sonarr_defaults["profile_name"],
        "activeAnimeDirectory": sonarr_defaults["root_folder"],
        "activeAnimeLanguageProfileId": sonarr_defaults["language_profile_id"],
        "is4k": False,
        "enableSeasonFolders": True,
        "isDefault": True,
        "externalUrl": f"http://{server_ip}:{sonarr.port}",
        "syncEnabled": True,
        "preventSearch": False,
    }
    sonarr_response = _upsert_setting(
        session,
        service_url(jellyseerr.port, "/api/v1/settings/sonarr"),
        sonarr_payload,
    )
    if sonarr_response.status_code not in (200, 201):
        return False, f"Sonarr Err: {sonarr_response.status_code}"

    if not initialized:
        for payload in (
            None,
            {},
            {
                "applicationTitle": "Jellyseerr",
                "applicationUrl": f"http://{server_ip}:{jellyseerr.port}",
            },
        ):
            init_response = session.post(
                service_url(jellyseerr.port, "/api/v1/settings/initialize"),
                json=payload,
                timeout=15,
            )
            if init_response.status_code in (200, 201, 204):
                initialized = True
                break
        if not initialized:
            logging.error("[Jellyseerr] Failed to finalize initialization request.")
            return False, "Init Err"

    logging.info("[Jellyseerr] Jellyseerr fully configured.")
    return True, ""
