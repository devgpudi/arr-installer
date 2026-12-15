# API interaction functions
import copy
import logging
import subprocess
import time
import xml.etree.ElementTree as ET

import requests

from config import ROOT_FOLDERS, SERVICES, internal_url, service_url


def wait_for_app_and_get_key(app_name: str) -> str | None:
    spec = SERVICES[app_name]
    key = None
    logging.info(f"[{app_name}] Extracting API Key...")
    for _ in range(45):
        try:
            out = subprocess.check_output(
                ["docker", "exec", spec.container_name, "cat", "/config/config.xml"],
                stderr=subprocess.DEVNULL,
                timeout=15,
            )
            tree = ET.fromstring(out)
            found_key = tree.find("ApiKey").text
            if found_key:
                key = found_key
                break
        except Exception:
            pass
        time.sleep(2)

    if not key:
        logging.error(
            f"[{app_name}] Timed out waiting for config.xml API Key extraction."
        )
        return None

    logging.info(
        f"[{app_name}] Found API Key. Waiting for API readiness on port {spec.port}..."
    )
    headers = {"X-Api-Key": key}
    test_url = service_url(spec.port, f"/api/{spec.api_version}/system/status")

    for _ in range(30):
        try:
            res = requests.get(test_url, headers=headers, timeout=2)
            if res.status_code == 200:
                logging.info(f"[{app_name}] API is Online and ready.")
                return key
        except Exception:
            pass
        time.sleep(2)

    logging.warning(
        f"[{app_name}] Timed out waiting for API readiness, but returning key anyway."
    )
    return key


def set_servarr_credentials(
    app_name: str, api_key: str, username: str, password: str
) -> tuple[bool, str]:
    spec = SERVICES[app_name]
    headers = {"X-Api-Key": api_key, "Content-Type": "application/json"}
    url = service_url(spec.port, f"/api/{spec.api_version}/config/host")
    logging.info(f"[{app_name}] Configuring credentials via API...")
    # Retry loop to handle RemoteDisconnected during app self-restart
    res = None
    for attempt in range(20):
        try:
            res = requests.get(url, headers=headers, timeout=5)
            break
        except Exception as e:
            logging.warning(
                f"[{app_name}] GET attempt {attempt + 1} failed: {e}. Retrying..."
            )
            time.sleep(5)

    if res is None:
        logging.error(f"[{app_name}] All GET attempts failed.")
        return False, "Req Error"

    try:
        if res.status_code == 200:
            config = res.json()
            config["authenticationMethod"] = "forms"
            config["username"] = username
            config["password"] = password
            config["passwordConfirmation"] = password
            put_url = f"{url}/{config.get('id', 1)}"
            put_res = requests.put(put_url, headers=headers, json=config, timeout=5)

            if put_res.status_code in (200, 201, 202):
                logging.info(f"[{app_name}] Successfully set credentials.")
                return True, ""

            logging.error(
                f"[{app_name}] Failed to PUT host config. "
                f"HTTP {put_res.status_code}: {put_res.text}"
            )
            return False, f"HTTP {put_res.status_code}"

        logging.error(
            f"[{app_name}] Failed to GET host config. "
            f"HTTP {res.status_code}: {res.text}"
        )
        return False, f"GET: {res.status_code}"
    except Exception:
        logging.exception(f"[{app_name}] Exception during credential setup.")
        return False, "Req Error"


def configure_prowlarr_app(
    prowlarr_key: str, app_name: str, app_key: str
) -> tuple[bool, str]:
    prowlarr = SERVICES["prowlarr"]
    app = SERVICES[app_name]
    url_schema = service_url(
        prowlarr.port, f"/api/{prowlarr.api_version}/applications/schema"
    )
    url_post = service_url(
        prowlarr.port, f"/api/{prowlarr.api_version}/applications"
    )
    headers = {"X-Api-Key": prowlarr_key, "Content-Type": "application/json"}
    logging.info(f"[Prowlarr] Linking App {app_name}...")
    try:
        existing = requests.get(url_post, headers=headers, timeout=10).json()
        if any(
            item.get("name", "").lower() == app_name.lower()
            for item in existing
        ):
            logging.info(f"[Prowlarr] {app_name} is already linked.")
            return True, ""

        schemas = requests.get(url_schema, headers=headers, timeout=10).json()
        schema = next(
            (
                item
                for item in schemas
                if item.get("implementation", "").lower() == app_name.lower()
            ),
            None,
        )
        if not schema:
            logging.error(f"[Prowlarr] Schema for {app_name} not found.")
            return False, "No Schema"

        schema["name"] = app.label
        schema["syncLevel"] = "fullSync"
        schema["appProfileId"] = 1

        for field in schema.get("fields", []):
            if field["name"] == "prowlarrUrl":
                field["value"] = internal_url("prowlarr")
            elif field["name"] == "baseUrl":
                field["value"] = internal_url(app_name)
            elif field["name"] == "apiKey":
                field["value"] = app_key

        for _ in range(3):
            res = requests.post(url_post, json=schema, headers=headers, timeout=15)
            if res.status_code in (200, 201, 202):
                logging.info(f"[Prowlarr] Successfully linked {app_name}.")
                return True, ""
            time.sleep(2)
        logging.error(
            f"[Prowlarr] Failed to link {app_name}. "
            f"HTTP {res.status_code}: {res.text}"
        )
        return False, f"HTTP {res.status_code}"
    except Exception:
        logging.exception(f"[Prowlarr] Exception linking {app_name}")
        return False, "Req Error"


def configure_prowlarr_flaresolverr(prowlarr_key: str) -> tuple[bool, str]:
    prowlarr = SERVICES["prowlarr"]
    url_schema = service_url(
        prowlarr.port, f"/api/{prowlarr.api_version}/indexerproxy/schema"
    )
    url_post = service_url(
        prowlarr.port, f"/api/{prowlarr.api_version}/indexerproxy"
    )
    headers = {"X-Api-Key": prowlarr_key, "Content-Type": "application/json"}
    logging.info("[Prowlarr] Linking FlareSolverr...")
    try:
        existing = requests.get(url_post, headers=headers, timeout=10).json()
        if any(item.get("name") == "FlareSolverr" for item in existing):
            return True, ""

        schemas = requests.get(url_schema, headers=headers, timeout=10).json()
        schema = next(
            (
                item
                for item in schemas
                if item.get("implementation") == "FlareSolverr"
            ),
            None,
        )
        if not schema:
            return False, "No Schema"

        schema["name"] = "FlareSolverr"
        schema["tags"] = []
        for field in schema.get("fields", []):
            if field["name"] == "host":
                field["value"] = internal_url("flaresolverr")

        res = requests.post(url_post, json=schema, headers=headers, timeout=15)
        if res.status_code in (200, 201, 202):
            logging.info("[Prowlarr] Successfully linked FlareSolverr.")
            return True, ""
        logging.error(
            f"[Prowlarr] Failed to link FlareSolverr. "
            f"HTTP {res.status_code}: {res.text}"
        )
        return False, f"HTTP {res.status_code}"
    except Exception:
        logging.exception("[Prowlarr] Exception linking FlareSolverr")
        return False, "Req Error"


def _merge_schema_fields(resource: dict, schema: dict) -> dict:
    """Applies schema values to the nested fields array used by Servarr APIs."""
    schema_fields = [
        dict(field)
        for field in schema.get("fields", [])
        if field.get("name")
    ]
    existing_fields = resource.get("fields")
    if not isinstance(existing_fields, list):
        resource["fields"] = schema_fields
        return resource

    existing_by_name = {
        field.get("name"): field
        for field in existing_fields
        if isinstance(field, dict) and field.get("name")
    }
    for field in schema_fields:
        current = existing_by_name.get(field["name"])
        if current is None:
            existing_fields.append(field)
        else:
            current["value"] = field.get("value")
    return resource


def configure_download_client(
    app_name: str,
    api_key: str,
    username: str,
    password: str,
) -> tuple[bool, str]:
    app = SERVICES[app_name]
    qbittorrent = SERVICES["qbittorrent"]
    url_schema = service_url(
        app.port, f"/api/{app.api_version}/downloadclient/schema"
    )
    url_post = service_url(
        app.port, f"/api/{app.api_version}/downloadclient"
    )
    headers = {"X-Api-Key": api_key, "Content-Type": "application/json"}
    logging.info(f"[{app_name}] Adding qBittorrent Download Client...")
    try:
        existing = requests.get(url_post, headers=headers, timeout=10)
        existing_client = None
        if existing.status_code == 200:
            existing_client = next(
                (
                    client
                    for client in existing.json()
                    if client.get("implementation") == "QBittorrent"
                ),
                None,
            )

        schema_res = requests.get(url_schema, headers=headers, timeout=10)
        if schema_res.status_code != 200:
            logging.error(
                f"[{app_name}] Failed to fetch DC Schema: {schema_res.status_code}"
            )
            return False, f"HTTP {schema_res.status_code}"

        schema = next(
            (
                item
                for item in schema_res.json()
                if item.get("implementation") == "QBittorrent"
            ),
            None,
        )
        if not schema:
            logging.error(f"[{app_name}] qBittorrent schema not found in app.")
            return False, "No Schema"

        schema["name"] = "qBittorrent"
        schema["enable"] = True
        for field in schema.get("fields", []):
            name = field.get("name")
            if name == "host":
                field["value"] = qbittorrent.container_name
            elif name == "port":
                field["value"] = qbittorrent.port
            elif name == "username":
                field["value"] = username
            elif name == "password":
                field["value"] = password
            elif name == "tvCategory" and app_name in ("sonarr", "prowlarr"):
                field["value"] = "tv"
            elif name == "movieCategory" and app_name in ("radarr", "prowlarr"):
                field["value"] = "movies"

        if existing_client and existing_client.get("id") is not None:
            updated = _merge_schema_fields(
                copy.deepcopy(existing_client), schema
            )
            updated["enable"] = True

            res = requests.put(
                f"{url_post}/{existing_client['id']}",
                json=updated,
                headers=headers,
                timeout=15,
            )
            if res.status_code in (200, 201, 202):
                logging.info(
                    f"[{app_name}] qBittorrent Download Client updated "
                    "(including credentials)."
                )
                return True, "Updated"

            logging.error(
                f"[{app_name}] Failed to update DC config. "
                f"HTTP {res.status_code}: {res.text}"
            )
            return False, f"HTTP {res.status_code}"

        res = requests.post(url_post, json=schema, headers=headers, timeout=15)
        if res.status_code in (200, 201, 202):
            logging.info(
                f"[{app_name}] qBittorrent Download Client added successfully."
            )
            return True, ""

        logging.error(
            f"[{app_name}] Failed to post DC config. "
            f"HTTP {res.status_code}: {res.text}"
        )
        return False, f"HTTP {res.status_code}"
    except Exception:
        logging.exception(f"[{app_name}] Exception adding Download Client.")
        return False, "Req Error"


def get_servarr_defaults(app_name: str, api_key: str) -> dict:
    app = SERVICES[app_name]
    headers = {"X-Api-Key": api_key}
    logging.info(
        f"[{app_name}] Fetching Root Folders and Profiles for Jellyseerr setup..."
    )
    try:
        profiles = requests.get(
            service_url(app.port, f"/api/{app.api_version}/qualityprofile"),
            headers=headers,
            timeout=5,
        ).json()
        root_folders = requests.get(
            service_url(app.port, f"/api/{app.api_version}/rootfolder"),
            headers=headers,
            timeout=5,
        ).json()

        default_profile = profiles[0] if profiles else {"id": 1, "name": "Any"}
        desired_path = ROOT_FOLDERS.get(app_name, "/data/media")
        default_root = next(
            (
                folder
                for folder in root_folders
                if folder.get("path") == desired_path
            ),
            None,
        )
        if not default_root and root_folders:
            default_root = root_folders[0]

        defaults = {
            "profile_id": default_profile.get("id", 1),
            "profile_name": default_profile.get("name", "Any"),
            "root_folder": default_root.get("path", desired_path)
            if default_root
            else desired_path,
        }

        if app_name == "sonarr":
            res = requests.get(
                service_url(
                    app.port, f"/api/{app.api_version}/languageprofile"
                ),
                headers=headers,
                timeout=5,
            )
            language_profiles = res.json() if res.status_code == 200 else []
            defaults["language_profile_id"] = (
                language_profiles[0].get("id", 1)
                if language_profiles
                else 1
            )

        return defaults
    except Exception:
        logging.exception(f"[{app_name}] Error fetching defaults, returning fallbacks.")
        fallback = {
            "profile_id": 1,
            "profile_name": "Any",
            "root_folder": ROOT_FOLDERS.get(app_name, "/data/media"),
        }
        if app_name == "sonarr":
            fallback["language_profile_id"] = 1
        return fallback


def ensure_servarr_root_folder(
    app_name: str, api_key: str, path: str
) -> bool:
    app = SERVICES[app_name]
    headers = {"X-Api-Key": api_key, "Content-Type": "application/json"}
    logging.info(f"[{app_name}] Ensuring root folder exists: {path}")

    root_folders = None
    for _ in range(10):
        try:
            root_res = requests.get(
                service_url(app.port, f"/api/{app.api_version}/rootfolder"),
                headers=headers,
                timeout=10,
            )
            if root_res.status_code == 200:
                root_folders = root_res.json()
                break
            logging.warning(
                "[%s] Root folder API returned HTTP %s; retrying.",
                app_name,
                root_res.status_code,
            )
        except Exception as exc:
            logging.warning("[%s] Root folder API not ready: %s", app_name, exc)
        time.sleep(2)

    if root_folders is None:
        logging.error("[%s] Failed to fetch root folders.", app_name)
        return False

    if any(folder.get("path") == path for folder in root_folders):
        return True

    try:
        create_res = requests.post(
            service_url(app.port, f"/api/{app.api_version}/rootfolder"),
            headers=headers,
            json={"path": path},
            timeout=10,
        )
        if create_res.status_code in (200, 201):
            logging.info(f"[{app_name}] Created root folder entry: {path}")
            return True

        logging.error(
            "[%s] Failed creating root folder %s. HTTP %s: %s",
            app_name,
            path,
            create_res.status_code,
            create_res.text,
        )
        return False
    except Exception:
        logging.exception(f"[{app_name}] Exception ensuring root folder {path}.")
        return False
