# ARR services setup (Sonarr, Radarr, Prowlarr)
import logging

from api import (
    ensure_servarr_root_folder,
    set_servarr_credentials,
    wait_for_app_and_get_key,
)
from config import ROOT_FOLDERS, SERVICES
from status import Status


def boot_and_auth_servarr(
    app_id: str,
    keys: dict,
    user: str,
    passwd: str,
    update_fn,
) -> bool:
    spec = SERVICES[app_id]
    update_fn(spec.label, "api", Status.IN_PROGRESS, "Waiting for API")
    key = wait_for_app_and_get_key(app_id)
    if not key:
        update_fn(spec.label, "api", Status.ERROR, "Boot failed")
        return False

    keys[app_id] = key
    update_fn(spec.label, "api", Status.SUCCESS, "Online")

    update_fn(spec.label, "auth", Status.IN_PROGRESS, "Applying credentials")
    auth_ok, message = set_servarr_credentials(app_id, key, user, passwd)
    update_fn(
        spec.label,
        "auth",
        Status.SUCCESS if auth_ok else Status.ERROR,
        "Configured" if auth_ok else f"Failed ({message})",
    )

    root_folder = ROOT_FOLDERS.get(app_id)
    if root_folder:
        root_ok = ensure_servarr_root_folder(app_id, key, root_folder)
        if not root_ok:
            logging.warning(
                "[%s] Root folder could not be created: %s", app_id, root_folder
            )
            update_fn(spec.label, "link", Status.WARNING, "Root folder missing")
        else:
            update_fn(spec.label, "link", Status.INFO, "Root folder ready")

    return auth_ok
