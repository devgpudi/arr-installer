# Dashy configuration
import logging
from pathlib import Path

import yaml

from config import DASHY_WEATHER_ENV, SERVICE_DIRS, SERVICES, UPDATES_TOPIC

DASHY_SERVICE_SECTIONS = (
    {
        "name": "Mídia",
        "icon": "fas fa-photo-film",
        "tags": ("midia", "filmes", "series", "legendas"),
        "services": ("jellyfin", "jellyseerr", "radarr", "sonarr", "bazarr"),
    },
    {
        "name": "Downloads",
        "icon": "fas fa-download",
        "tags": ("downloads", "torrent", "indexadores"),
        "services": ("qbittorrent", "prowlarr", "jackett", "flaresolverr"),
    },
    {
        "name": "Ferramentas",
        "icon": "fas fa-toolbox",
        "tags": ("dashboard", "ferramentas"),
        "services": ("dashy",),
    },
)

SEARCH_ENGINES = (
    {"title": "DuckDuckGo", "url": "https://duckduckgo.com/?q="},
    {"title": "Google", "url": "https://www.google.com/search?q="},
    {"title": "YouTube", "url": "https://www.youtube.com/results?search_query="},
)


def _build_widgets(
    timezone: str,
    weather_city: str | None,
    weather_api_key: str | None,
) -> list[dict]:
    widgets = [
        {
            "type": "clock",
            "options": {
                "timeZone": timezone,
                "format": "pt-BR",
                "hideDate": False,
                "hideSeconds": True,
            },
        }
    ]

    if weather_city and weather_api_key:
        widgets.append(
            {
                "type": "weather",
                "useProxy": True,
                "options": {
                    "apiKey": DASHY_WEATHER_ENV,
                    "city": weather_city,
                    "units": "metric",
                    "hideDetails": True,
                },
            }
        )

    widgets.append(
        {
            "type": "custom-search",
            "options": {
                "placeholder": "Pesquise na web...",
                "openingMethod": "newtab",
                "engines": [dict(engine) for engine in SEARCH_ENGINES],
            },
        }
    )
    return widgets


def _build_items(
    service_keys: tuple[str, ...] | list[str],
    selected_services: set[str],
    server_ip: str,
    tags: tuple[str, ...] = (),
) -> list[dict]:
    items = []
    for key in service_keys:
        spec = SERVICES[key]
        if key not in selected_services or not spec.dashboard:
            continue
        url = f"http://{server_ip}:{spec.port}"
        if key == "ntfy":
            url = f"{url}/{UPDATES_TOPIC}"
        items.append(
            {
                "title": spec.label,
                "description": spec.description,
                "icon": spec.icon,
                "url": url,
                "statusCheck": True,
                "tags": list(tags),
            }
        )
    return items


def _build_updates_section(
    selected_services: set[str],
    server_ip: str,
) -> dict | None:
    if "ntfy" not in selected_services:
        return None
    ntfy = SERVICES["ntfy"]
    return {
        "name": "Atualizações",
        "icon": "fas fa-bell",
        "displayData": {"cols": 1, "cutToHeight": True},
        "widgets": [
            {
                "type": "ntfy-stream",
                "useProxy": False,
                "options": {
                    "title": "Atualizações disponíveis",
                    "server_url": f"http://{server_ip}:{ntfy.port}",
                    "topic": UPDATES_TOPIC,
                },
            }
        ],
        "items": _build_items(
            ("ntfy",),
            selected_services,
            server_ip,
            ("atualizacoes", "notificacoes"),
        ),
    }


def _build_sections(
    selected_services: set[str],
    server_ip: str,
    widgets: list[dict],
) -> list[dict]:
    sections: list[dict] = [
        {
            "name": "Visão geral",
            "icon": "fas fa-house",
            "displayData": {"cols": 5, "cutToHeight": True},
            "widgets": widgets,
        }
    ]
    grouped: set[str] = set()
    updates_section = _build_updates_section(selected_services, server_ip)
    if updates_section:
        sections.append(updates_section)
        grouped.add("ntfy")

    for category in DASHY_SERVICE_SECTIONS:
        items = _build_items(
            category["services"],
            selected_services,
            server_ip,
            category["tags"],
        )
        if not items:
            continue
        grouped.update(category["services"])
        sections.append(
            {
                "name": category["name"],
                "icon": category["icon"],
                "displayData": {
                    "cols": 2 if len(items) > 1 else 1,
                    "cutToHeight": True,
                },
                "items": items,
            }
        )

    remaining = [
        key
        for key in SERVICES
        if key in selected_services
        and key not in grouped
        and SERVICES[key].dashboard
    ]
    if remaining:
        sections.append(
            {
                "name": "Outros",
                "icon": "fas fa-cubes",
                "displayData": {
                    "cols": 2 if len(remaining) > 1 else 1,
                    "cutToHeight": True,
                },
                "items": _build_items(
                    remaining, selected_services, server_ip, ("outros",)
                ),
            }
        )

    return sections


def pre_configure_dashy(
    base_path: Path,
    selected_services: set[str],
    server_ip: str,
    *,
    timezone: str = "UTC",
    weather_city: str | None = None,
    weather_api_key: str | None = None,
):
    config_file = base_path / SERVICE_DIRS["dashy"] / "conf.yml"
    config_file.parent.mkdir(parents=True, exist_ok=True)

    widgets = _build_widgets(timezone, weather_city, weather_api_key)
    sections = _build_sections(selected_services, server_ip, widgets)

    document = {
        "pageInfo": {
            "title": "ARR Stack",
            "description": "Central de mídia, downloads e serviços",
            "color": "#cba6f7",
            "navLinks": [
                {
                    "title": "GitHub",
                    "path": "https://github.com/devgpudi/arr-installer",
                },
                {
                    "title": "Documentação",
                    "path": "https://github.com/devgpudi/arr-installer#readme",
                },
            ],
        },
        "appConfig": {
            "theme": "catppuccin",
            "layout": "masonry",
            "iconSize": "medium",
            "language": "pt",
            "webSearch": {
                "searchEngine": "duckduckgo",
                "openingMethod": "newtab",
                "openUrlsDirectly": True,
            },
        },
        "sections": sections,
    }

    if config_file.exists():
        backup = config_file.with_name("conf.yml.bak")
        backup.write_text(
            config_file.read_text(encoding="utf-8"), encoding="utf-8"
        )
        logging.info("Backed up existing Dashy configuration to %s", backup)

    config_file.write_text(
        yaml.safe_dump(document, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    logging.info("Generated Dashy configuration.")
