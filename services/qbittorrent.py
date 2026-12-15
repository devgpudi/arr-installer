# qBittorrent service setup
import base64
import hashlib
import logging
import os
import subprocess

from config import SERVICE_DIRS, SERVICES, TORRENT_PATH

QBITTORRENT_CONF = (
    f"{SERVICE_DIRS['qbittorrent']}/qBittorrent/qBittorrent.conf"
)


def qbittorrent_password_hash(password: str) -> str:
    """Builds the PBKDF2-SHA512 value expected by qBittorrent's WebUI."""
    salt = os.urandom(16)
    derived_key = hashlib.pbkdf2_hmac(
        "sha512", password.encode("utf-8"), salt, 100_000, dklen=64
    )
    salt_b64 = base64.b64encode(salt).decode("ascii")
    key_b64 = base64.b64encode(derived_key).decode("ascii")
    return f"@ByteArray({salt_b64}:{key_b64})"


def _conf_value(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def update_qbittorrent_credentials(text: str, username: str, password: str) -> str:
    """Updates WebUI credentials while preserving every other setting.

    Supports both qBittorrent layouts: a dedicated ``[WebUI]`` section and the
    legacy ``[Preferences]`` section with ``WebUI\\...`` keys.
    """
    hashed = qbittorrent_password_hash(password)
    lines = text.splitlines()

    has_webui_section = any(line.strip() == "[WebUI]" for line in lines)
    has_legacy_keys = any(
        line.strip().startswith(r"WebUI\Username=")
        or line.strip().startswith(r"WebUI\Password_PBKDF2=")
        for line in lines
    )
    use_webui_section = has_webui_section and not has_legacy_keys
    section = "[WebUI]" if use_webui_section else "[Preferences]"
    user_key = "Username" if use_webui_section else r"WebUI\Username"
    pass_key = (
        "Password_PBKDF2" if use_webui_section else r"WebUI\Password_PBKDF2"
    )

    output: list[str] = []
    in_section = False
    found_section = False
    wrote_user = False
    wrote_pass = False

    def flush_missing_keys() -> None:
        nonlocal wrote_user, wrote_pass
        if not wrote_user:
            output.append(f"{user_key}={_conf_value(username)}")
            wrote_user = True
        if not wrote_pass:
            output.append(f'{pass_key}="{hashed}"')
            wrote_pass = True

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            if in_section:
                flush_missing_keys()
            in_section = stripped == section
            if in_section:
                found_section = True
            output.append(line)
            continue

        if in_section:
            if stripped.startswith(f"{user_key}="):
                output.append(f"{user_key}={_conf_value(username)}")
                wrote_user = True
                continue
            if stripped.startswith(f"{pass_key}="):
                output.append(f'{pass_key}="{hashed}"')
                wrote_pass = True
                continue
        output.append(line)

    if in_section:
        flush_missing_keys()
    elif not found_section:
        if output and output[-1] != "":
            output.append("")
        output.append(section)
        flush_missing_keys()

    return "\n".join(output) + "\n"


def _qbittorrent_is_running() -> bool:
    container = SERVICES["qbittorrent"].container_name
    try:
        result = subprocess.run(
            [
                "docker",
                "inspect",
                "-f",
                "{{.State.Running}}",
                container,
            ],
            capture_output=True,
            text=True,
            check=False,
            timeout=15,
        )
    except Exception as exc:
        logging.debug("Could not inspect qBittorrent container: %s", exc)
        return False
    return result.returncode == 0 and result.stdout.strip().lower() == "true"


def _stop_qbittorrent() -> None:
    """Stops the container so qBittorrent cannot overwrite the edited config."""
    if not _qbittorrent_is_running():
        return

    container = SERVICES["qbittorrent"].container_name
    logging.info("Stopping qBittorrent to update its saved credentials...")
    result = subprocess.run(
        ["docker", "stop", container],
        capture_output=True,
        text=True,
        check=False,
        timeout=90,
    )
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(
            "Could not stop qBittorrent before updating its credentials: "
            f"{detail}"
        )


def pre_configure_qbittorrent(
    base_path,
    username: str,
    password: str,
    save_path: str = TORRENT_PATH,
    stop_running: bool = True,
):
    """Seeds or updates qBittorrent with the shared admin credentials."""
    config_file = base_path / QBITTORRENT_CONF
    if stop_running:
        _stop_qbittorrent()

    if config_file.exists():
        text = config_file.read_text(encoding="utf-8")
        updated = update_qbittorrent_credentials(text, username, password)
        config_file.write_text(updated, encoding="utf-8")
        logging.info("Updated qBittorrent WebUI credentials in the existing config.")
        return

    webui_port = SERVICES["qbittorrent"].port
    torrent_port = SERVICES["qbittorrent"].extra_ports[0]
    content = f"""[LegalNotice]
Accepted=true

[BitTorrent]
Session\\DefaultSavePath={save_path}
Session\\Port={torrent_port}
Session\\TempPathEnabled=false

[Preferences]
Connection\\UPnP=false
WebUI\\Port={webui_port}
WebUI\\LocalHostAuth=true
WebUI\\AuthSubnetWhitelistEnabled=false
WebUI\\HostHeaderValidation=true
WebUI\\ServerDomains=*
WebUI\\CSRFProtection=true
WebUI\\Username={_conf_value(username)}
WebUI\\Password_PBKDF2="{qbittorrent_password_hash(password)}"
"""
    config_file.parent.mkdir(parents=True, exist_ok=True)
    config_file.write_text(content, encoding="utf-8")
    logging.info("Pre-configured qBittorrent with WebUI authentication.")
