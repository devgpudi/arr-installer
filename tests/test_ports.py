from pathlib import Path

import docker as docker_module
from models import InstallConfig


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


def test_find_port_conflicts_ignores_our_own_containers(monkeypatch):
    monkeypatch.setattr(
        docker_module, "_containers_publishing_port", lambda port: ["radarr"]
    )
    monkeypatch.setattr(docker_module, "_port_is_free", lambda host, port: True)

    assert docker_module.find_port_conflicts(make_config({"radarr"})) == {}


def test_find_port_conflicts_reports_foreign_containers(monkeypatch):
    monkeypatch.setattr(
        docker_module,
        "_containers_publishing_port",
        lambda port: ["some-other-app"],
    )
    monkeypatch.setattr(docker_module, "_port_is_free", lambda host, port: True)

    conflicts = docker_module.find_port_conflicts(make_config({"sonarr"}))

    assert conflicts == {8989: ["some-other-app"]}


def test_find_port_conflicts_reports_host_processes(monkeypatch):
    monkeypatch.setattr(
        docker_module, "_containers_publishing_port", lambda port: []
    )
    monkeypatch.setattr(
        docker_module, "_port_is_free", lambda host, port: port != 7878
    )

    conflicts = docker_module.find_port_conflicts(make_config({"radarr"}))

    assert conflicts == {7878: []}


def test_check_port_conflicts_fails_in_non_interactive_mode(monkeypatch):
    monkeypatch.setattr(
        docker_module, "find_port_conflicts", lambda config: {7878: ["other"]}
    )

    assert docker_module.check_port_conflicts(make_config({"radarr"}), False) is False


def test_find_port_conflicts_checks_ntfy_port_and_skips_diun(monkeypatch):
    checked_ports = []

    def fake_publishing(port):
        checked_ports.append(port)
        return []

    monkeypatch.setattr(
        docker_module, "_containers_publishing_port", fake_publishing
    )
    monkeypatch.setattr(docker_module, "_port_is_free", lambda host, port: True)

    docker_module.find_port_conflicts(make_config({"ntfy", "diun"}))

    assert checked_ports == [8090]


def test_find_port_conflicts_checks_jackett_port(monkeypatch):
    checked_ports = []

    def fake_publishing(port):
        checked_ports.append(port)
        return []

    monkeypatch.setattr(
        docker_module, "_containers_publishing_port", fake_publishing
    )
    monkeypatch.setattr(docker_module, "_port_is_free", lambda host, port: True)

    docker_module.find_port_conflicts(make_config({"jackett"}))

    assert checked_ports == [9117]


def test_find_port_conflicts_checks_qbittorrent_peer_port(monkeypatch):
    checked_ports = []

    def fake_publishing(port):
        checked_ports.append(port)
        return []

    monkeypatch.setattr(
        docker_module, "_containers_publishing_port", fake_publishing
    )
    monkeypatch.setattr(docker_module, "_port_is_free", lambda host, port: True)

    docker_module.find_port_conflicts(make_config({"qbittorrent"}))

    assert 8080 in checked_ports
    assert 6881 in checked_ports
