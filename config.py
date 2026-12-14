# Configuration constants and service definitions
import os

# Service choices for the installer
SERVICE_CHOICES = [
    {
        "name": "qBittorrent",
        "value": "qbittorrent",
        "checked": True,
        "description": "Torrent client",
    },
    {
        "name": "Prowlarr",
        "value": "prowlarr",
        "checked": True,
        "description": "Indexer manager",
    },
    {
        "name": "Radarr",
        "value": "radarr",
        "checked": True,
        "description": "Movie collection manager",
    },
    {
        "name": "Sonarr",
        "value": "sonarr",
        "checked": True,
        "description": "TV series collection manager",
    },
    {
        "name": "Jellyfin",
        "value": "jellyfin",
        "checked": True,
        "description": "Media server",
    },
    {
        "name": "Jellyseerr",
        "value": "jellyseerr",
        "checked": True,
        "description": "Request management for Jellyfin",
    },
    {
        "name": "Bazarr",
        "value": "bazarr",
        "checked": True,
        "description": "Subtitle management",
    },
    {
        "name": "FlareSolverr",
        "value": "flaresolverr",
        "checked": True,
        "description": "Cloudflare bypass for indexers",
    },
    {
        "name": "Dashy",
        "value": "dashy",
        "checked": True,
        "description": "Dashboard for all services",
    },
]

# Default paths
DEFAULT_INSTALL_PATH = "C:\\Server" if os.name == "nt" else "/opt/server"

# Host used by the installer to reach service ports published by Docker.
# When ports are bound to a specific LAN IP, that IP replaces localhost.
API_HOST = "localhost"


def set_api_host(host: str) -> None:
    global API_HOST
    API_HOST = host


def service_url(port: int, path: str = "") -> str:
    return f"http://{API_HOST}:{port}{path}"


# Service directory mappings
SERVICE_DIRS = {
    "qbittorrent": "config/qbittorrent",
    "prowlarr": "config/prowlarr",
    "radarr": "config/radarr",
    "sonarr": "config/sonarr",
    "jellyfin": "config/jellyfin",
    "jellyseerr": "config/jellyseerr",
    "bazarr": "config/bazarr",
    "dashy": "config/dashy",
}
