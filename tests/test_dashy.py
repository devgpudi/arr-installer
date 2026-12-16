import yaml

from config import DASHY_WEATHER_ENV
from services.dashy import pre_configure_dashy


def load_dashy_config(tmp_path):
    config_file = tmp_path / "config/dashy/conf.yml"
    data = yaml.safe_load(config_file.read_text(encoding="utf-8"))
    return config_file, data


def service_items(data):
    return [
        item
        for section in data["sections"]
        for item in section.get("items", [])
    ]


def overview_widgets(data):
    section = next(
        section for section in data["sections"] if section["name"] == "Visão geral"
    )
    return {widget["type"]: widget for widget in section["widgets"]}


def test_dashy_config_is_modern_and_only_includes_selected_services(tmp_path):
    pre_configure_dashy(
        tmp_path,
        {"radarr", "jellyseerr"},
        "192.168.1.10",
        timezone="America/Sao_Paulo",
    )

    _, data = load_dashy_config(tmp_path)

    assert data["pageInfo"]["title"] == "ARR Stack"
    assert data["appConfig"]["theme"] == "catppuccin"
    assert data["appConfig"]["layout"] == "masonry"
    assert data["appConfig"]["language"] == "pt"
    assert data["appConfig"]["webSearch"]["searchEngine"] == "duckduckgo"
    assert data["appConfig"]["webSearch"]["openUrlsDirectly"] is True

    sections = {section["name"]: section for section in data["sections"]}
    assert "Visão geral" in sections
    assert "Mídia" in sections
    assert "Downloads" not in sections
    assert "Ferramentas" not in sections

    items = service_items(data)
    assert {item["title"] for item in items} == {"Radarr", "Jellyseerr"}
    assert {item["url"] for item in items} == {
        "http://192.168.1.10:7878",
        "http://192.168.1.10:5055",
    }
    assert all(item["statusCheck"] is True for item in items)

    widgets = overview_widgets(data)
    assert set(widgets) == {"clock", "custom-search"}
    assert widgets["clock"]["options"]["timeZone"] == "America/Sao_Paulo"
    assert widgets["clock"]["options"]["format"] == "pt-BR"
    search = widgets["custom-search"]["options"]
    assert search["placeholder"] == "Pesquise na web..."
    assert [engine["title"] for engine in search["engines"]] == [
        "DuckDuckGo",
        "Google",
        "YouTube",
    ]


def test_dashy_groups_services_by_category(tmp_path):
    pre_configure_dashy(
        tmp_path,
        {"sonarr", "qbittorrent", "prowlarr", "jackett", "bazarr"},
        "10.0.0.5",
    )

    _, data = load_dashy_config(tmp_path)
    sections = {section["name"]: section for section in data["sections"]}

    assert [section["name"] for section in data["sections"]] == [
        "Visão geral",
        "Mídia",
        "Downloads",
    ]
    assert [item["title"] for item in sections["Mídia"]["items"]] == [
        "Sonarr",
        "Bazarr",
    ]
    assert [item["title"] for item in sections["Downloads"]["items"]] == [
        "qBittorrent",
        "Prowlarr",
        "Jackett",
    ]
    assert sections["Downloads"]["items"][2]["url"] == "http://10.0.0.5:9117"


def test_dashy_shows_jackett_alone_in_downloads(tmp_path):
    pre_configure_dashy(tmp_path, {"jackett"}, "10.0.0.5")

    _, data = load_dashy_config(tmp_path)
    sections = {section["name"]: section for section in data["sections"]}

    assert [item["title"] for item in sections["Downloads"]["items"]] == [
        "Jackett"
    ]


def test_dashy_shows_ntfy_update_feed_when_selected(tmp_path):
    pre_configure_dashy(tmp_path, {"ntfy", "diun"}, "10.0.0.5")

    _, data = load_dashy_config(tmp_path)
    sections = {section["name"]: section for section in data["sections"]}

    assert [section["name"] for section in data["sections"]] == [
        "Visão geral",
        "Atualizações",
    ]
    updates = sections["Atualizações"]
    assert [item["title"] for item in updates["items"]] == ["Atualizações"]
    assert updates["items"][0]["url"] == "http://10.0.0.5:8090/arr-updates"
    assert "Diun" not in {
        item["title"] for section in data["sections"] for item in section.get("items", [])
    }
    widget = updates["widgets"][0]
    assert widget["type"] == "ntfy-stream"
    assert widget["useProxy"] is False
    assert widget["options"]["server_url"] == "http://10.0.0.5:8090"
    assert widget["options"]["topic"] == "arr-updates"
    assert widget["options"]["title"] == "Atualizações disponíveis"


def test_dashy_omits_updates_section_without_ntfy(tmp_path):
    pre_configure_dashy(tmp_path, {"radarr", "diun"}, "10.0.0.5")

    _, data = load_dashy_config(tmp_path)
    sections = {section["name"]: section for section in data["sections"]}

    assert "Atualizações" not in sections
    assert {item["title"] for item in service_items(data)} == {"Radarr"}


def test_dashy_weather_widget_uses_env_placeholder(tmp_path):
    pre_configure_dashy(
        tmp_path,
        {"dashy"},
        "10.0.0.5",
        timezone="UTC",
        weather_city="Sao Paulo",
        weather_api_key="secret-weather-key",
    )

    config_file, data = load_dashy_config(tmp_path)
    widgets = overview_widgets(data)
    weather = widgets["weather"]

    assert weather["useProxy"] is True
    assert weather["options"]["apiKey"] == DASHY_WEATHER_ENV
    assert weather["options"]["city"] == "Sao Paulo"
    assert weather["options"]["units"] == "metric"
    assert weather["options"]["hideDetails"] is True
    assert "secret-weather-key" not in config_file.read_text(encoding="utf-8")


def test_dashy_config_backs_up_existing_file(tmp_path):
    config_file = tmp_path / "config/dashy/conf.yml"
    config_file.parent.mkdir(parents=True)
    config_file.write_text("old: true\n", encoding="utf-8")

    pre_configure_dashy(tmp_path, {"sonarr"}, "10.0.0.5")

    backup = config_file.with_name("conf.yml.bak")
    assert backup.read_text(encoding="utf-8") == "old: true\n"
    _, data = load_dashy_config(tmp_path)
    assert service_items(data)[0]["title"] == "Sonarr"
