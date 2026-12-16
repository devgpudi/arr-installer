import yaml

from services.updates import (
    build_diun_config,
    build_diun_images,
    pre_configure_updates,
)


def test_diun_config_publishes_to_internal_ntfy():
    config = build_diun_config()

    assert config["db"]["path"] == "/data/diun.db"
    assert config["watch"]["schedule"] == "0 */6 * * *"
    assert config["watch"]["firstCheckNotif"] is False
    assert config["providers"]["file"]["filename"] == "/etc/diun/images.yml"
    ntfy = config["notif"]["ntfy"]
    assert ntfy["endpoint"] == "http://ntfy:80"
    assert ntfy["topic"] == "arr-updates"


def test_diun_images_watch_selected_services_and_handle_jellyfin():
    images = build_diun_images({"radarr", "jellyfin"})
    by_name = {entry["name"]: entry for entry in images}

    assert set(by_name) == {
        "lscr.io/linuxserver/radarr:7.0.3",
        "lscr.io/linuxserver/jellyfin:version-12.4ubu2604",
    }
    assert by_name["lscr.io/linuxserver/radarr:7.0.3"]["watch_mode"] == "semver"
    jellyfin = by_name["lscr.io/linuxserver/jellyfin:version-12.4ubu2604"]
    assert jellyfin["watch_mode"] == "all"
    assert jellyfin["include_tags"] == [r"^version-\d+\.\d+"]
    assert "latest" in jellyfin["exclude_tags"]


def test_diun_images_include_ntfy_and_diun_pair():
    images = build_diun_images({"ntfy"})
    names = {entry["name"] for entry in images}

    assert "binwiederhier/ntfy:v2.38.4" in names
    assert "crazymax/diun:4.34.0" in names


def test_pre_configure_updates_writes_files_and_creates_folders(tmp_path):
    pre_configure_updates(tmp_path, {"ntfy", "diun", "radarr", "jellyfin"})

    diun_file = tmp_path / "config/diun/diun.yml"
    images_file = tmp_path / "config/diun/images.yml"
    assert (tmp_path / "config/ntfy").is_dir()

    config = yaml.safe_load(diun_file.read_text(encoding="utf-8"))
    assert config["notif"]["ntfy"]["topic"] == "arr-updates"
    images = yaml.safe_load(images_file.read_text(encoding="utf-8"))
    by_name = {entry["name"]: entry for entry in images}
    assert set(by_name) == {
        "lscr.io/linuxserver/radarr:7.0.3",
        "lscr.io/linuxserver/jellyfin:version-12.4ubu2604",
        "binwiederhier/ntfy:v2.38.4",
        "crazymax/diun:4.34.0",
    }
    assert by_name["lscr.io/linuxserver/jellyfin:version-12.4ubu2604"][
        "include_tags"
    ] == [r"^version-\d+\.\d+"]


def test_pre_configure_updates_skips_when_not_selected(tmp_path):
    pre_configure_updates(tmp_path, {"radarr"})

    assert not (tmp_path / "config/diun").exists()
    assert not (tmp_path / "config/ntfy").exists()
