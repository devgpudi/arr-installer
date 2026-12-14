# ARR services setup (Sonarr, Radarr, Prowlarr)
import logging

from api import (
    ensure_servarr_root_folder,
    set_servarr_credentials,
    wait_for_app_and_get_key,
)
from status import Status

ROOT_FOLDERS = {
    "radarr": "/data/media/movies",
    "sonarr": "/data/media/tv",
}


def boot_and_auth_servarr(
    app_id: str,
    display_name: str,
    port: int,
    version: str,
    keys: dict,
    user: str,
    passwd: str,
    update_fn,
):
    update_fn(display_name, "api", Status.IN_PROGRESS, "Waiting for API")
    key = wait_for_app_and_get_key(app_id, port)
    if not key:
        update_fn(display_name, "api", Status.ERROR, "Boot failed")
        return False

    keys[app_id] = key
    update_fn(display_name, "api", Status.SUCCESS, "Online")

    update_fn(display_name, "auth", Status.IN_PROGRESS, "Applying credentials")
    auth_ok, message = set_servarr_credentials(app_id, port, key, user, passwd, version)
    update_fn(
        display_name,
        "auth",
        Status.SUCCESS if auth_ok else Status.ERROR,
        "Configured" if auth_ok else f"Failed ({message})",
    )

    root_folder = ROOT_FOLDERS.get(app_id)
    if root_folder:
        root_ok = ensure_servarr_root_folder(app_id, key, port, root_folder)
        if not root_ok:
            logging.warning(
                "[%s] Root folder could not be created: %s", app_id, root_folder
            )
            update_fn(display_name, "link", Status.WARNING, "Root folder missing")
        else:
            update_fn(display_name, "link", Status.INFO, "Root folder ready")

    return True
