from pathlib import Path

from docker import build_compose
from models import InstallConfig

ALL_SERVICES = {
    "qbittorrent",
    "prowlarr",
    "radarr",
    "sonarr",
    "jellyfin",
    "jellyseerr",
    "bazarr",
    "flaresolverr",
    "dashy",
}


def make_config(selected_services: set[str], bind_ip: bool = False) -> InstallConfig:
    return InstallConfig(
        install_path=Path("C:/Server"),
        timezone="UTC",
        selected_services=selected_services,
        admin_user="admin",
        admin_pass="password123",
        admin_email="admin@example.com",
        server_ip="192.168.1.10",
        bind_ip=bind_ip,
        puid=1000,
        pgid=1000,
    )


def test_compose_contains_all_services_and_no_obsolete_version():
    document = build_compose(make_config(ALL_SERVICES))

    assert "version" not in document
    assert set(document["services"]) == {
        "qbittorrent",
        "prowlarr",
        "radarr",
        "sonarr",
        "jellyfin",
        "seerr",
        "bazarr",
        "flaresolverr",
        "dashy",
    }
    assert "hermes" not in str(document).lower()
    assert "docker-proxy" not in str(document).lower()


def test_compose_publishes_qbittorrent_peer_port_and_healthchecks():
    document = build_compose(make_config(ALL_SERVICES))
    qbittorrent = document["services"]["qbittorrent"]

    assert "6881:6881/tcp" in qbittorrent["ports"]
    assert "6881:6881/udp" in qbittorrent["ports"]
    assert "healthcheck" in qbittorrent
    assert "healthcheck" in document["services"]["prowlarr"]
    assert "healthcheck" in document["services"]["jellyfin"]


def test_compose_binds_ports_to_selected_ip_when_requested():
    document = build_compose(make_config(ALL_SERVICES, bind_ip=True))

    for service in document["services"].values():
        for port in service.get("ports", []):
            assert port.startswith("192.168.1.10:")


def test_compose_seerr_is_hardened_and_uses_internal_service_name():
    document = build_compose(make_config({"jellyseerr"}))
    seerr = document["services"]["seerr"]

    assert seerr["init"] is True
    assert "no-new-privileges:true" in seerr["security_opt"]
    assert seerr["cap_drop"] == ["ALL"]
