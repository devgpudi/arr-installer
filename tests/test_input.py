from pathlib import Path

import pytest
import yaml

from input import load_install_config, parse_ipv4, validate_install_path


def write_config(tmp_path: Path, **overrides) -> Path:
    data = {
        "install_path": str(tmp_path / "server"),
        "timezone": "UTC",
        "services": ["jellyseerr"],
        "admin_user": "admin",
        "admin_pass": "password123",
        "admin_email": "admin@example.com",
        "server_ip": "127.0.0.1",
    }
    data.update(overrides)
    config_file = tmp_path / "install.yml"
    config_file.write_text(yaml.safe_dump(data), encoding="utf-8")
    return config_file


def test_load_install_config_normalizes_services(tmp_path):
    config = load_install_config(write_config(tmp_path))

    assert config.selected_services == {
        "jellyseerr",
        "jellyfin",
        "radarr",
        "sonarr",
    }
    assert config.install_path == (tmp_path / "server").resolve()
    assert config.admin_pass == "password123"


def test_load_install_config_accepts_jackett_without_prowlarr(tmp_path):
    config = load_install_config(write_config(tmp_path, services=["jackett"]))

    assert config.selected_services == {"jackett"}


def test_load_install_config_normalizes_ntfy_with_diun(tmp_path):
    config = load_install_config(write_config(tmp_path, services=["ntfy"]))

    assert config.selected_services == {"ntfy", "diun"}


def test_load_install_config_can_skip_directory_creation(tmp_path):
    config = load_install_config(write_config(tmp_path), create_path=False)

    assert config.install_path == (tmp_path / "server").resolve()
    assert not config.install_path.exists()


def test_load_install_config_rejects_unknown_keys(tmp_path):
    config_file = write_config(tmp_path, unexpected="value")

    with pytest.raises(ValueError, match="Unknown config keys"):
        load_install_config(config_file)


def test_load_install_config_rejects_bind_ip_that_is_not_local(tmp_path):
    config_file = write_config(
        tmp_path,
        server_ip="203.0.113.10",
        bind_ip=True,
    )

    with pytest.raises(ValueError, match="not assigned to this machine"):
        load_install_config(config_file)


def test_load_install_config_requires_credentials(tmp_path):
    config_file = write_config(tmp_path)
    data = yaml.safe_load(config_file.read_text(encoding="utf-8"))
    data.pop("admin_pass")
    config_file.write_text(yaml.safe_dump(data), encoding="utf-8")

    with pytest.raises(ValueError, match="Missing required config key: admin_pass"):
        load_install_config(config_file)


def test_load_install_config_accepts_weather_settings(tmp_path):
    config = load_install_config(
        write_config(
            tmp_path,
            weather_city="  Sao Paulo  ",
            weather_api_key="  weather-key  ",
        )
    )

    assert config.weather_city == "Sao Paulo"
    assert config.weather_api_key == "weather-key"


def test_load_install_config_requires_complete_weather_settings(tmp_path):
    with pytest.raises(ValueError, match="provided together"):
        load_install_config(write_config(tmp_path, weather_city="Sao Paulo"))

    with pytest.raises(ValueError, match="provided together"):
        load_install_config(write_config(tmp_path, weather_api_key="weather-key"))


def test_validate_install_path_rejects_files(tmp_path):
    file_path = tmp_path / "not-a-directory"
    file_path.write_text("content", encoding="utf-8")

    with pytest.raises(ValueError, match="not a directory"):
        validate_install_path(str(file_path))


def test_parse_ipv4_normalizes_and_rejects_invalid_values():
    assert parse_ipv4(" 192.168.1.10 ") == "192.168.1.10"

    with pytest.raises(ValueError):
        parse_ipv4("not-an-ip")
