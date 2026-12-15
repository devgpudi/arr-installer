import base64
import hashlib
import logging

import services.qbittorrent as qbittorrent_module
from config import service_url, set_api_host
from input import _validate_ipv4
from services.qbittorrent import (
    pre_configure_qbittorrent,
    qbittorrent_password_hash,
    update_qbittorrent_credentials,
)
from utils import SecretFilter, register_secret


def test_ipv4_validation_accepts_and_rejects_expected_values():
    assert _validate_ipv4("192.168.1.10") is True
    assert _validate_ipv4("127.0.0.1") is True
    assert _validate_ipv4("not-an-ip") is not True
    assert _validate_ipv4("999.1.1.1") is not True


def test_qbittorrent_hash_matches_expected_pbkdf2_format():
    encoded = qbittorrent_password_hash("password123")

    assert encoded.startswith("@ByteArray(")
    assert encoded.endswith(")")

    payload = encoded[len("@ByteArray(") : -1]
    salt_b64, key_b64 = payload.split(":")
    salt = base64.b64decode(salt_b64)
    key = base64.b64decode(key_b64)

    assert len(salt) == 16
    assert len(key) == 64
    assert key == hashlib.pbkdf2_hmac("sha512", b"password123", salt, 100_000, 64)


def test_qbittorrent_preconfig_uses_linuxserver_config_path(tmp_path, monkeypatch):
    monkeypatch.setattr(
        qbittorrent_module, "_qbittorrent_is_running", lambda: False
    )
    pre_configure_qbittorrent(tmp_path, "admin", "password123")

    conf = tmp_path / "config/qbittorrent/qBittorrent/qBittorrent.conf"
    assert conf.exists()

    text = conf.read_text(encoding="utf-8")
    assert "WebUI\\Username=admin" in text
    assert 'WebUI\\Password_PBKDF2="@ByteArray(' in text
    assert "WebUI\\AuthSubnetWhitelistEnabled=false" in text
    assert "WebUI\\HostHeaderValidation=true" in text
    assert "WebUI\\ServerDomains=*" in text
    assert "Session\\TempPathEnabled=false" in text
    assert "Session\\Port=6881" in text


def test_qbittorrent_credential_update_preserves_other_settings():
    original = (
        "[Preferences]\n"
        "WebUI\\Port=8080\n"
        "WebUI\\Username=old-user\n"
        'WebUI\\Password_PBKDF2="old-hash"\n'
        "WebUI\\HostHeaderValidation=true\n"
        "WebUI\\CSRFProtection=true\n"
    )

    updated = update_qbittorrent_credentials(
        original, "new-user", "new-password"
    )

    assert "WebUI\\Port=8080" in updated
    assert "WebUI\\HostHeaderValidation=true" in updated
    assert "WebUI\\CSRFProtection=true" in updated
    assert "WebUI\\Username=new-user" in updated
    assert "WebUI\\Username=old-user" not in updated
    assert '"old-hash"' not in updated
    assert 'WebUI\\Password_PBKDF2="@ByteArray(' in updated


def test_qbittorrent_credential_update_supports_webui_section():
    original = (
        "[WebUI]\n"
        "Username=old-user\n"
        'Password_PBKDF2="old-hash"\n'
        "Port=8080\n"
    )

    updated = update_qbittorrent_credentials(original, "admin", "password123")

    assert "Username=admin" in updated
    assert "Username=old-user" not in updated
    assert "Port=8080" in updated
    assert 'Password_PBKDF2="@ByteArray(' in updated


def test_secret_filter_redacts_registered_password():
    register_secret("super-secret-password")
    record = logging.LogRecord(
        "test",
        logging.INFO,
        __file__,
        1,
        "login with %s",
        ("super-secret-password",),
        None,
    )

    SecretFilter().filter(record)

    assert record.getMessage() == "login with ***"


def test_service_url_follows_configured_host():
    set_api_host("localhost")
    assert service_url(8989, "/ping") == "http://localhost:8989/ping"

    set_api_host("192.168.1.10")
    assert service_url(5055) == "http://192.168.1.10:5055"

    set_api_host("localhost")
