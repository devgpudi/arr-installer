# Configuration constants and service definitions
import os
from dataclasses import dataclass

# Default paths
DEFAULT_INSTALL_PATH = "C:\\Server" if os.name == "nt" else "/opt/server"

# Host used by the installer to reach service ports published by Docker.
# When ports are bound to a specific LAN IP, that IP replaces localhost.
API_HOST = "localhost"

# Environment variable used by Dashy to substitute the weather API key server-side.
DASHY_WEATHER_ENV = "DASHY_WEATHER_API_KEY"

# Topic used by Diun to publish image update notifications to ntfy.
UPDATES_TOPIC = "arr-updates"
UPDATES_SCHEDULE = "0 */6 * * *"

# Shared container paths. Keep them here so Compose, Jellyfin, Radarr, Sonarr,
# Bazarr and the qBittorrent seed always agree.
TORRENT_PATH = "/data/torrents"
MEDIA_PATHS = {
    "movies": "/data/media/movies",
    "tv": "/data/media/tv",
}
ROOT_FOLDERS = {
    "radarr": MEDIA_PATHS["movies"],
    "sonarr": MEDIA_PATHS["tv"],
}


def set_api_host(host: str) -> None:
    global API_HOST
    API_HOST = host


def service_url(port: int, path: str = "") -> str:
    return f"http://{API_HOST}:{port}{path}"


@dataclass(frozen=True)
class ServiceSpec:
    """Single source of truth for names, ports, images and UI metadata."""

    key: str
    label: str
    description: str
    port: int
    image: str
    icon: str
    healthcheck_path: str = "/"
    healthcheck_auth: bool = False
    api_version: str = "v3"
    extra_ports: tuple[int, ...] = ()
    container_port: int | None = None
    compose_name: str | None = None
    checked: bool = True
    selectable: bool = True
    dashboard: bool = True
    update_watch_mode: str = "semver"
    update_include_tags: tuple[str, ...] = ()
    update_exclude_tags: tuple[str, ...] = ()

    @property
    def container_name(self) -> str:
        return self.compose_name or self.key

    @property
    def internal_port(self) -> int:
        """Port the application listens on inside its container."""
        return self.container_port or self.port


# Images are pinned to tested upstream versions for reproducible installs.
# Update the tags here (and in README.md) when you intentionally upgrade.
SERVICES: dict[str, ServiceSpec] = {
    "qbittorrent": ServiceSpec(
        key="qbittorrent",
        label="qBittorrent",
        description="Torrent client",
        port=8080,
        image="lscr.io/linuxserver/qbittorrent:5.3.1",
        icon="fas fa-download",
        healthcheck_auth=True,
        api_version="v2",
        extra_ports=(6881,),
    ),
    "prowlarr": ServiceSpec(
        key="prowlarr",
        label="Prowlarr",
        description="Indexer manager",
        port=9696,
        image="lscr.io/linuxserver/prowlarr:3.1.0",
        icon="fas fa-search",
        healthcheck_path="/ping",
        api_version="v1",
    ),
    "jackett": ServiceSpec(
        key="jackett",
        label="Jackett",
        description="Optional Torznab indexer proxy",
        port=9117,
        image="lscr.io/linuxserver/jackett:0.25.164",
        icon="fas fa-search-plus",
        api_version="v2.0",
        checked=False,
    ),
    "radarr": ServiceSpec(
        key="radarr",
        label="Radarr",
        description="Movie collection manager",
        port=7878,
        image="lscr.io/linuxserver/radarr:7.0.3",
        icon="fas fa-film",
        healthcheck_path="/ping",
    ),
    "sonarr": ServiceSpec(
        key="sonarr",
        label="Sonarr",
        description="TV series collection manager",
        port=8989,
        image="lscr.io/linuxserver/sonarr:4.0.20",
        icon="fas fa-tv",
        healthcheck_path="/ping",
    ),
    "jellyfin": ServiceSpec(
        key="jellyfin",
        label="Jellyfin",
        description="Media server",
        port=8096,
        image="lscr.io/linuxserver/jellyfin:version-12.4ubu2604",
        icon="fas fa-play-circle",
        healthcheck_path="/health",
        api_version="v1",
        update_watch_mode="all",
        update_include_tags=(r"^version-\d+\.\d+",),
        update_exclude_tags=("latest", "nightly", "unstable", "rc", "beta"),
    ),
    "jellyseerr": ServiceSpec(
        key="jellyseerr",
        label="Jellyseerr",
        description="Request management for Jellyfin",
        port=5055,
        image="ghcr.io/seerr-team/seerr:v3.0.1",
        icon="fas fa-list",
        api_version="v1",
        compose_name="seerr",
    ),
    "bazarr": ServiceSpec(
        key="bazarr",
        label="Bazarr",
        description="Subtitle management",
        port=6767,
        image="lscr.io/linuxserver/bazarr:1.6.3",
        icon="fas fa-closed-captioning",
        api_version="v1",
    ),
    "flaresolverr": ServiceSpec(
        key="flaresolverr",
        label="FlareSolverr",
        description="Cloudflare bypass for indexers",
        port=8191,
        image="flaresolverr/flaresolverr:v3.5.2",
        icon="fas fa-shield-alt",
        api_version="v1",
    ),
    "dashy": ServiceSpec(
        key="dashy",
        label="Dashy",
        description="Dashboard for all services",
        port=4000,
        image="lissy93/dashy:4.10.4",
        icon="fas fa-tachometer-alt",
        api_version="v1",
        container_port=8080,
    ),
    "ntfy": ServiceSpec(
        key="ntfy",
        label="Atualizações",
        description="Feed de atualizações de imagens via Diun",
        port=8090,
        image="binwiederhier/ntfy:v2.38.4",
        icon="fas fa-bell",
        healthcheck_path="/v1/health",
        api_version="v1",
        container_port=80,
        checked=False,
    ),
    "diun": ServiceSpec(
        key="diun",
        label="Diun",
        description="Monitor de novas versões de imagens Docker",
        port=0,
        image="crazymax/diun:4.34.0",
        icon="fas fa-arrows-rotate",
        checked=False,
        selectable=False,
        dashboard=False,
    ),
}


def internal_url(key: str, path: str = "") -> str:
    """URL used for container-to-container traffic (Compose network)."""
    spec = SERVICES[key]
    return f"http://{spec.container_name}:{spec.internal_port}{path}"


# Order used by the live status table and the final summary.
STATUS_ORDER = (
    "dashy",
    "ntfy",
    "prowlarr",
    "jackett",
    "radarr",
    "sonarr",
    "jellyfin",
    "jellyseerr",
    "bazarr",
    "qbittorrent",
    "flaresolverr",
)

# Service choices for the installer
SERVICE_CHOICES = [
    {
        "name": spec.label,
        "value": key,
        "checked": spec.checked,
        "description": spec.description,
    }
    for key, spec in SERVICES.items()
    if spec.selectable
]

# Selecting a service can pull in required companions.
SERVICE_IMPLICATIONS = {
    "jellyseerr": {"jellyfin", "radarr", "sonarr"},
    "flaresolverr": {"prowlarr"},
    "ntfy": {"diun"},
    "diun": {"ntfy"},
}


def normalize_services(selected: set[str]) -> set[str]:
    """Adds services required by the selected ones."""
    normalized = set(selected)
    for service, dependencies in SERVICE_IMPLICATIONS.items():
        if service in normalized:
            normalized.update(dependencies)
    return normalized


# Service directory mappings (FlareSolverr keeps no persistent state).
SERVICE_DIRS = {
    key: f"config/{key}" for key in SERVICES if key != "flaresolverr"
}
