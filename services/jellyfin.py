# Jellyfin service setup
import logging
import time

import requests

from config import MEDIA_PATHS, SERVICES, service_url
from status import Status


def create_jellyfin_default_libraries(username: str, password: str) -> bool:
    spec = SERVICES["jellyfin"]
    auth_headers = {
        "Content-Type": "application/json",
        "X-Emby-Authorization": (
            'MediaBrowser Client="ARR Installer", Device="ARR Installer", '
            'DeviceId="arr-installer", Version="1.0.0"'
        ),
    }
    desired_libraries = [
        {
            "name": "Movies",
            "collection_type": "movies",
            "path": MEDIA_PATHS["movies"],
        },
        {
            "name": "TV Shows",
            "collection_type": "tvshows",
            "path": MEDIA_PATHS["tv"],
        },
    ]

    logging.info("[Jellyfin] Ensuring default libraries exist...")
    try:
        auth_res = requests.post(
            service_url(spec.port, "/Users/AuthenticateByName"),
            headers=auth_headers,
            json={"Username": username, "Pw": password},
            timeout=10,
        )
        if auth_res.status_code != 200:
            logging.error(
                "[Jellyfin] Failed to authenticate to create libraries. HTTP %s",
                auth_res.status_code,
            )
            return False

        token = auth_res.json().get("AccessToken")
        if not token:
            logging.error(
                "[Jellyfin] No access token returned while creating libraries."
            )
            return False

        headers = {"X-Emby-Token": token}
        existing_names = set()
        existing_paths = set()
        try:
            existing_res = requests.get(
                service_url(spec.port, "/Library/VirtualFolders"),
                headers=headers,
                timeout=10,
            )
            if existing_res.status_code == 200:
                for folder in existing_res.json():
                    if folder.get("Name"):
                        existing_names.add(folder["Name"])
                    for location in folder.get("Locations", []) or []:
                        existing_paths.add(location)
        except Exception:
            logging.warning(
                "[Jellyfin] Could not enumerate existing virtual folders "
                "before creation."
            )

        created_any = False
        for library in desired_libraries:
            if (
                library["name"] in existing_names
                or library["path"] in existing_paths
            ):
                continue

            create_res = requests.post(
                service_url(spec.port, "/Library/VirtualFolders"),
                headers=headers,
                params={
                    "name": library["name"],
                    "collectionType": library["collection_type"],
                    "paths": library["path"],
                    "refreshLibrary": "true",
                },
                timeout=15,
            )
            if create_res.status_code not in (200, 204):
                logging.error(
                    "[Jellyfin] Failed creating library %s. HTTP %s: %s",
                    library["name"],
                    create_res.status_code,
                    create_res.text,
                )
                return False

            logging.info(
                "[Jellyfin] Created library %s at %s.",
                library["name"],
                library["path"],
            )
            created_any = True

        if created_any:
            time.sleep(2)
        return True
    except Exception:
        logging.exception("[Jellyfin] Exception creating default libraries.")
        return False


def get_jellyfin_libraries(username: str, password: str) -> list[str]:
    spec = SERVICES["jellyfin"]
    auth_headers = {
        "Content-Type": "application/json",
        "X-Emby-Authorization": (
            'MediaBrowser Client="ARR Installer", Device="ARR Installer", '
            'DeviceId="arr-installer", Version="1.0.0"'
        ),
    }
    logging.info("[Jellyfin] Connecting to fetch libraries for Jellyseerr...")
    try:
        auth_res = requests.post(
            service_url(spec.port, "/Users/AuthenticateByName"),
            headers=auth_headers,
            json={"Username": username, "Pw": password},
            timeout=10,
        )
        if auth_res.status_code != 200:
            logging.error(
                "[Jellyfin] Failed to authenticate to get libraries. HTTP %s",
                auth_res.status_code,
            )
            return []

        auth_data = auth_res.json()
        user_id = auth_data.get("User", {}).get("Id")
        token = auth_data.get("AccessToken")

        views_res = requests.get(
            service_url(spec.port, f"/Users/{user_id}/Views"),
            headers={"X-Emby-Token": token},
            timeout=10,
        )
        if views_res.status_code != 200:
            logging.error(
                "[Jellyfin] Failed to fetch Views. HTTP %s",
                views_res.status_code,
            )
            return []

        libraries = [
            item.get("Name")
            for item in views_res.json().get("Items", [])
            if item.get("CollectionType") in {"movies", "tvshows"}
        ]
        logging.info("[Jellyfin] Found libraries: %s", libraries)
        return libraries
    except Exception:
        logging.exception("[Jellyfin] Exception fetching libraries.")
        return []


def boot_and_auth_jellyfin(user: str, passwd: str, update_fn) -> bool:
    spec = SERVICES["jellyfin"]
    app_name = spec.label
    update_fn(app_name, "api", Status.IN_PROGRESS, "Waiting for API")

    ready = False
    logging.info("[%s] Waiting for system initialization...", app_name)
    for _ in range(45):
        try:
            if (
                requests.get(
                    service_url(spec.port, "/System/Info/Public"), timeout=2
                ).status_code
                == 200
            ):
                ready = True
                break
        except Exception:
            pass
        time.sleep(2)

    if not ready:
        logging.error("[%s] Timed out waiting for API boot.", app_name)
        update_fn(app_name, "api", Status.ERROR, "Boot failed")
        return False

    update_fn(app_name, "api", Status.SUCCESS, "Online")
    update_fn(app_name, "auth", Status.IN_PROGRESS, "Running setup")

    try:
        info = requests.get(
            service_url(spec.port, "/System/Info/Public"), timeout=5
        ).json()
        if not info.get("StartupWizardCompleted"):
            logging.info(
                "[%s] Waiting for Startup Wizard to become ready...", app_name
            )
            wizard_ready = False
            last_status = None
            last_error = None
            for _ in range(60):
                try:
                    probe = requests.get(
                        service_url(spec.port, "/Startup/Configuration"),
                        timeout=3,
                    )
                    last_status = probe.status_code
                    if probe.status_code == 200:
                        wizard_ready = True
                        break
                except Exception as e:
                    last_error = e
                time.sleep(3)

            if not wizard_ready:
                logging.error(
                    "[%s] Wizard API never became ready. "
                    "Last status=%s Last error=%s",
                    app_name,
                    last_status,
                    last_error,
                )
                update_fn(app_name, "auth", Status.ERROR, "Wizard timeout")
                return False

            logging.info(
                "[%s] Bypassing Startup Wizard and creating Admin User...",
                app_name,
            )
            conf_res = requests.post(
                service_url(spec.port, "/Startup/Configuration"),
                json={
                    "UICulture": "en-US",
                    "MetadataCountryCode": "US",
                    "MetadataLanguage": "en",
                },
                timeout=5,
            )
            if conf_res.status_code not in (200, 204):
                logging.error(
                    "[%s] Startup/Configuration failed: %s",
                    app_name,
                    conf_res.status_code,
                )
                update_fn(app_name, "auth", Status.ERROR, "Config step failed")
                return False
            time.sleep(2)

            # Jellyfin quirk: GET /Startup/User must be called before POSTing,
            # otherwise the server may return HTTP 500.
            try:
                requests.get(service_url(spec.port, "/Startup/User"), timeout=5)
            except Exception as e:
                logging.warning("[%s] GET /Startup/User failed: %s", app_name, e)

            res1 = requests.post(
                service_url(spec.port, "/Startup/User"),
                json={"Name": user, "Password": passwd},
                timeout=5,
            )
            res2 = requests.post(
                service_url(spec.port, "/Startup/Complete"), json={}, timeout=5
            )

            if res1.status_code in (200, 204) and res2.status_code in (200, 204):
                logging.info("[%s] Setup Complete successful.", app_name)
                if not create_jellyfin_default_libraries(user, passwd):
                    logging.warning(
                        "[%s] Default libraries could not be created yet.",
                        app_name,
                    )
                update_fn(app_name, "auth", Status.SUCCESS, "Configured")
                return True

            logging.error(
                "[%s] Failed wizard completion. Res1: %s, Res2: %s",
                app_name,
                res1.status_code,
                res2.status_code,
            )
            update_fn(
                app_name,
                "auth",
                Status.ERROR,
                f"HTTP {res1.status_code}|{res2.status_code}",
            )
            return False

        logging.info("[%s] StartupWizard already completed.", app_name)
        if create_jellyfin_default_libraries(user, passwd):
            update_fn(app_name, "auth", Status.SUCCESS, "Already configured")
        else:
            update_fn(
                app_name,
                "auth",
                Status.WARNING,
                "Check admin password",
            )
        return True
    except Exception:
        logging.exception("[%s] Exception during Jellyfin boot/auth.", app_name)
        update_fn(app_name, "auth", Status.ERROR, "Request error")
        return False
