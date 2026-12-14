# qBittorrent service setup
import base64
import hashlib
import logging
import os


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


def pre_configure_qbittorrent(
    base_path, username: str, password: str, save_path: str = "/data/torrents"
):
    """Seeds qBittorrent with authentication and the shared admin credentials."""
    config_file = base_path / "config/qbittorrent/qBittorrent/qBittorrent.conf"
    if config_file.exists():
        logging.info("qBittorrent configuration already exists; keeping it.")
        return

    content = f"""[LegalNotice]
Accepted=true

[BitTorrent]
Session\\DefaultSavePath={save_path}
Session\\Port=6881
Session\\TempPath={save_path}/temp

[Preferences]
Connection\\UPnP=false
WebUI\\Port=8080
WebUI\\LocalHostAuth=true
WebUI\\AuthSubnetWhitelistEnabled=false
WebUI\\HostHeaderValidation=false
WebUI\\CSRFProtection=true
WebUI\\Username={_conf_value(username)}
WebUI\\Password_PBKDF2="{qbittorrent_password_hash(password)}"
"""
    config_file.parent.mkdir(parents=True, exist_ok=True)
    config_file.write_text(content, encoding="utf-8")
    logging.info("Pre-configured qBittorrent with WebUI authentication.")
