from pathlib import Path

import yaml

from config import DASHY_WEATHER_ENV
from docker import build_compose, render_compose
from models import InstallConfig

ALL_SERVICES = {
    "qbittorrent",
    "prowlarr",
    "jackett",
    "radarr",
    "sonarr",
    "jellyfin",
    "jellyseerr",
    "bazarr",
    "flaresolverr",
    "dashy",
    "ntfy",
    "diun",
}


def make_config(
    selected_services: set[str],
    bind_ip: bool = False,
    weather_city: str | None = None,
    weather_api_key: str | None = None,
) -> InstallConfig:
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
        weather_city=weather_city,
        weather_api_key=weather_api_key,
    )


def test_compose_contains_all_services_and_no_obsolete_version():
    document = build_compose(make_config(ALL_SERVICES))

    assert "version" not in document
    assert set(document["services"]) == {
        "qbittorrent",
        "prowlarr",
        "jackett",
        "radarr",
        "sonarr",
        "jellyfin",
        "seerr",
        "bazarr",
        "flaresolverr",
        "dashy",
        "ntfy",
        "diun",
    }
    assert "hermes" not in str(document).lower()
    assert "docker-proxy" not in str(document).lower()


def test_compose_publishes_qbittorrent_peer_port_and_healthchecks():
    document = build_compose(make_config(ALL_SERVICES))
    qbittorrent = document["services"]["qbittorrent"]

    assert "6881:6881/tcp" in qbittorrent["ports"]
    assert "6881:6881/udp" in qbittorrent["ports"]
    assert qbittorrent["environment"]["TORRENTING_PORT"] == "6881"
    assert "./config/qbittorrent:/config" in qbittorrent["volumes"]
    assert "./config/jellyseerr:/app/config" in document["services"]["seerr"][
        "volumes"
    ]
    assert "healthcheck" in qbittorrent
    assert "healthcheck" in document["services"]["prowlarr"]
    assert "healthcheck" in document["services"]["jellyfin"]


def test_compose_adds_optional_jackett_with_persistent_config():
    document = build_compose(make_config({"jackett"}))
    jackett = document["services"]["jackett"]

    assert jackett["image"] == "lscr.io/linuxserver/jackett:0.25.164"
    assert jackett["ports"] == ["9117:9117/tcp"]
    assert "./config/jackett:/config" in jackett["volumes"]
    assert jackett["environment"]["AUTO_UPDATE"] == "false"
    assert "healthcheck" in jackett
    assert "jackett" not in build_compose(make_config({"radarr"}))["services"]


def test_compose_adds_optional_update_feed_without_docker_socket():
    document = build_compose(make_config({"ntfy"}))
    ntfy = document["services"]["ntfy"]
    diun = document["services"]["diun"]

    assert ntfy["image"] == "binwiederhier/ntfy:v2.38.4"
    assert ntfy["ports"] == ["8090:80/tcp"]
    assert ntfy["environment"]["NTFY_BASE_URL"] == "http://192.168.1.10:8090"
    assert "./config/ntfy:/var/cache/ntfy" in ntfy["volumes"]
    assert "healthcheck" in ntfy

    assert diun["image"] == "crazymax/diun:4.34.0"
    assert "ports" not in diun
    assert "./config/diun:/data" in diun["volumes"]
    assert (
        "./config/diun/diun.yml:/etc/diun/diun.yml:ro" in diun["volumes"]
    )
    assert (
        "./config/diun/images.yml:/etc/diun/images.yml:ro" in diun["volumes"]
    )
    assert diun["depends_on"] == ["ntfy"]
    assert "healthcheck" in diun
    assert "/var/run/docker.sock" not in str(document)
    assert "ntfy" not in build_compose(make_config({"radarr"}))["services"]


def test_compose_maps_dashy_published_port_to_container_port():
    document = build_compose(make_config({"dashy"}))
    dashy = document["services"]["dashy"]

    assert dashy["ports"] == ["4000:8080/tcp"]
    assert dashy["environment"]["PORT"] == "8080"


def test_compose_binds_dashy_ports_to_selected_ip_when_requested():
    document = build_compose(make_config({"dashy"}, bind_ip=True))

    assert document["services"]["dashy"]["ports"] == [
        "192.168.1.10:4000:8080/tcp"
    ]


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


def test_compose_exposes_dashy_weather_key_only_when_configured():
    without_weather = build_compose(make_config({"dashy"}))
    assert DASHY_WEATHER_ENV not in without_weather["services"]["dashy"]["environment"]

    with_weather = build_compose(
        make_config(
            {"dashy"},
            weather_city="Sao Paulo",
            weather_api_key="secret-weather-key",
        )
    )
    assert with_weather["services"]["dashy"]["environment"][DASHY_WEATHER_ENV] == (
        "secret-weather-key"
    )


def test_compose_images_are_pinned_to_tested_versions():
    document = build_compose(make_config(ALL_SERVICES))
    images = {
        service["image"] for service in document["services"].values()
    }

    assert all(not image.endswith(":latest") for image in images)
    assert document["services"]["radarr"]["image"] == (
        "lscr.io/linuxserver/radarr:7.0.3"
    )
    assert document["services"]["jackett"]["image"] == (
        "lscr.io/linuxserver/jackett:0.25.164"
    )
    assert document["services"]["ntfy"]["image"] == (
        "binwiederhier/ntfy:v2.38.4"
    )
    assert document["services"]["diun"]["image"] == (
        "crazymax/diun:4.34.0"
    )
    assert document["services"]["seerr"]["image"] == (
        "ghcr.io/seerr-team/seerr:v3.0.1"
    )


def test_qbittorrent_healthcheck_accepts_authenticated_webui():
    document = build_compose(make_config({"qbittorrent"}))
    test_command = document["services"]["qbittorrent"]["healthcheck"]["test"][1]

    assert "401" in test_command
    assert "403" in test_command
    assert "%{http_code}" in test_command


def test_render_compose_returns_valid_yaml_with_header():
    text = render_compose(make_config(ALL_SERVICES))
    document = yaml.safe_load(text)

    assert text.startswith("# Generated by ARR Stack Installer")
    assert set(document["services"]) == {
        "qbittorrent",
        "prowlarr",
        "jackett",
        "radarr",
        "sonarr",
        "jellyfin",
        "seerr",
        "bazarr",
        "flaresolverr",
        "dashy",
        "ntfy",
        "diun",
    }
