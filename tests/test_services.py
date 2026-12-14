import base64
import hashlib

from config import service_url, set_api_host
from input import _validate_ipv4
from services.qbittorrent import (
    pre_configure_qbittorrent,
    qbittorrent_password_hash,
)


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


def test_qbittorrent_preconfig_uses_linuxserver_config_path(tmp_path):
    pre_configure_qbittorrent(tmp_path, "admin", "password123")

    conf = tmp_path / "config/qbittorrent/qBittorrent/qBittorrent.conf"
    assert conf.exists()

    text = conf.read_text(encoding="utf-8")
    assert "WebUI\\Username=admin" in text
    assert 'WebUI\\Password_PBKDF2="@ByteArray(' in text
    assert "WebUI\\AuthSubnetWhitelistEnabled=false" in text


def test_service_url_follows_configured_host():
    set_api_host("localhost")
    assert service_url(8989, "/ping") == "http://localhost:8989/ping"

    set_api_host("192.168.1.10")
    assert service_url(5055) == "http://192.168.1.10:5055"

    set_api_host("localhost")
