from config import (
    SERVICE_CHOICES,
    SERVICE_DIRS,
    SERVICES,
    internal_url,
    normalize_services,
)


def test_service_metadata_has_unique_ports_and_pinned_images():
    ports = [spec.port for spec in SERVICES.values()]
    images = [spec.image for spec in SERVICES.values()]

    assert len(ports) == len(set(ports))
    assert all(not image.endswith(":latest") for image in images)


def test_internal_url_uses_container_names():
    assert internal_url("prowlarr") == "http://prowlarr:9696"
    assert internal_url("jellyseerr", "/api") == "http://seerr:5055/api"
    assert internal_url("qbittorrent") == "http://qbittorrent:8080"


def test_dashy_publishes_4000_and_listens_on_8080():
    dashy = SERVICES["dashy"]

    assert dashy.port == 4000
    assert dashy.internal_port == 8080
    assert internal_url("dashy") == "http://dashy:8080"


def test_internal_port_defaults_to_published_port():
    assert SERVICES["radarr"].internal_port == SERVICES["radarr"].port


def test_updates_feed_uses_ntfy_port_8090_and_hides_diun():
    ntfy = SERVICES["ntfy"]
    diun = SERVICES["diun"]
    values = {item["value"] for item in SERVICE_CHOICES}

    assert ntfy.port == 8090
    assert ntfy.internal_port == 80
    assert ntfy.checked is False
    assert internal_url("ntfy") == "http://ntfy:80"
    assert "ntfy" in values
    assert diun.port == 0
    assert diun.selectable is False
    assert diun.dashboard is False
    assert "diun" not in values


def test_jackett_is_optional_and_uses_port_9117():
    jackett = SERVICES["jackett"]
    choice = next(item for item in SERVICE_CHOICES if item["value"] == "jackett")

    assert jackett.port == 9117
    assert jackett.internal_port == 9117
    assert jackett.checked is False
    assert choice["checked"] is False
    assert internal_url("jackett") == "http://jackett:9117"


def test_service_directories_skip_flaresolverr():
    assert "flaresolverr" not in SERVICE_DIRS
    assert SERVICE_DIRS["jellyseerr"] == "config/jellyseerr"
    assert SERVICE_DIRS["jackett"] == "config/jackett"
    assert SERVICE_DIRS["ntfy"] == "config/ntfy"
    assert SERVICE_DIRS["diun"] == "config/diun"


def test_normalize_services_adds_required_companions():
    assert normalize_services({"jellyseerr"}) == {
        "jellyseerr",
        "jellyfin",
        "radarr",
        "sonarr",
    }
    assert normalize_services({"flaresolverr"}) == {
        "flaresolverr",
        "prowlarr",
    }
    assert normalize_services({"jackett"}) == {"jackett"}
    assert normalize_services({"ntfy"}) == {"ntfy", "diun"}
    assert normalize_services({"diun"}) == {"diun", "ntfy"}
    assert normalize_services({"radarr"}) == {"radarr"}
