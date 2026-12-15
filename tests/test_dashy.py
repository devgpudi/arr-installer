import yaml

from services.dashy import pre_configure_dashy


def test_dashy_config_is_valid_and_only_includes_selected_services(tmp_path):
    pre_configure_dashy(tmp_path, {"radarr", "jellyseerr"}, "192.168.1.10")

    config_file = tmp_path / "config/dashy/conf.yml"
    data = yaml.safe_load(config_file.read_text(encoding="utf-8"))

    assert data["pageInfo"]["title"] == "ARR Stack"
    items = data["sections"][0]["items"]
    assert {item["title"] for item in items} == {"Radarr", "Jellyseerr"}
    assert {item["url"] for item in items} == {
        "http://192.168.1.10:7878",
        "http://192.168.1.10:5055",
    }
    assert all(item["statusCheck"] is True for item in items)


def test_dashy_config_backs_up_existing_file(tmp_path):
    config_file = tmp_path / "config/dashy/conf.yml"
    config_file.parent.mkdir(parents=True)
    config_file.write_text("old: true\n", encoding="utf-8")

    pre_configure_dashy(tmp_path, {"sonarr"}, "10.0.0.5")

    backup = config_file.with_name("conf.yml.bak")
    assert backup.read_text(encoding="utf-8") == "old: true\n"
    data = yaml.safe_load(config_file.read_text(encoding="utf-8"))
    assert data["sections"][0]["items"][0]["title"] == "Sonarr"
